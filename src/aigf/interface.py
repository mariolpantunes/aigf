__author__ = "Mário Antunes"
__version__ = "1.3.0"
__email__ = "mario.antunes@ua.pt"
__status__ = "Development"

import os
from abc import ABC, abstractmethod
from collections.abc import Callable, Coroutine, Sequence
from enum import Enum
from typing import Any


class _DefaultDirs:
    """Sentinel type: serve the conventional static folders."""


DEFAULT_STATIC_DIRS = _DefaultDirs()

UNKNOWN = None
"""Value that :func:`fog_grid` puts in hidden cells."""


def fog_grid(grid: list[list[Any]], center: tuple[int, int], radius: int, unknown: Any = UNKNOWN) -> list[list[Any]]:
    """
    Hides the cells of a 2D grid outside a square radius around a position.

    Args:
        grid (list[list[Any]]): Rows of cells, indexed ``grid[row][col]``.
        center (tuple[int, int]): ``(row, col)`` of the observer.
        radius (int): Chebyshev distance that stays visible.
        unknown (Any): Replacement for hidden cells.

    Returns:
        list[list[Any]]: A new grid; the input is not modified.
    """
    r0, c0 = center
    return [
        [cell if abs(r - r0) <= radius and abs(c - c0) <= radius else unknown for c, cell in enumerate(row)]
        for r, row in enumerate(grid)
    ]


class GameState(Enum):
    """
    Represents the high-level states of the game lifecycle.
    """
    LOBBY = 1     # Waiting for players or computing optimization
    RUNNING = 2   # Active simulation loop


class GameInterface(ABC):
    """
    Abstract Base Class for all games to be played by agents.
    Supports both real-time and discrete-time games.
    """

    def __init__(
        self,
        is_real_time: bool = False,
        fps: int = 30,
        maps_dir: str = "maps",
        static_dirs: Sequence[str] | None | _DefaultDirs = DEFAULT_STATIC_DIRS,
    ) -> None:
        """
        Initializes the GameInterface.

        Args:
            is_real_time (bool): Whether the game logic runs in real-time.
            fps (int): Target frames per second.
            maps_dir (str): Directory where map files are stored.
            static_dirs (Sequence[str] | None): Folders served over HTTP, searched in order
                (relative paths resolve against the working directory). The default serves the
                conventional ``frontend/``, ``viewer/``, ``game/frontend``, ``game/viewer`` of the
                working directory and of the main script. ``None`` serves no files at all
                (e.g. a pygame frontend); the package assets (``/aigf/framework.js``) are served
                whenever the value is not ``None``.
        """
        self.serve_static = static_dirs is not None
        self.static_dirs: list[str] | None = (
            None if static_dirs is None or isinstance(static_dirs, _DefaultDirs) else list(static_dirs)
        )
        self.state = GameState.LOBBY
        self.is_real_time = is_real_time
        self.fps = fps
        self.maps_dir = maps_dir
        self.current_map_name: str = ""

    @abstractmethod
    async def on_player_connect(self, player_id: int) -> None:
        """
        Called when a new agent connects.

        Args:
            player_id (int): The unique ID assigned to the connecting player.
        """
        pass

    @abstractmethod
    async def on_player_disconnect(self, player_id: int) -> None:
        """
        Called when an agent disconnects.

        Args:
            player_id (int): The ID of the disconnecting player.
        """
        pass

    async def on_handshake(self, player_id: int, data: dict[str, Any]) -> None:
        """
        Called after the initial handshake to process metadata (mode, id, etc).

        Args:
            player_id (int): The ID of the player (0 for system/frontend).
            data (Dict[str, Any]): The handshake payload.
        """
        pass

    @abstractmethod
    async def process_action(self, player_id: int, action: dict[str, Any]) -> None:
        """
        Processes an action or command from a specific player or the system.

        Args:
            player_id (int): The ID of the player sending the action (0 for system/frontend).
            action (Dict[str, Any]): The JSON action payload.
        """
        pass

    @abstractmethod
    async def tick(self, dt: float) -> None:
        """
        Called every frame if is_real_time is True and state is RUNNING.
        Handles physics and game logic updates.

        Args:
            dt (float): The time delta since the last frame (seconds).
        """
        pass

    @abstractmethod
    def get_state(self) -> dict[str, Any]:
        """
        Returns the full game state for the frontend viewer.

        Returns:
            Dict[str, Any]: The game state dictionary.
        """
        pass

    def get_agent_state(self, player_id: int) -> dict[str, Any]:
        """
        Returns the state sent to one agent (hidden-information games).

        Defaults to :meth:`get_state` filtered by :meth:`agent_mask`, so existing games
        are unaffected. Override :meth:`agent_mask`, or this method,
        when an agent must not see the full state (e.g. the opponent's hidden board).

        Args:
            player_id (int): The ID of the agent that receives the state.

        Returns:
            Dict[str, Any]: The agent's view of the game state.
        """
        state = self.get_state()
        mask = self.agent_mask(player_id)
        if mask is None:
            return state
        return {k: v for k, v in state.items() if k in mask}

    def agent_mask(self, player_id: int) -> set[str] | None:
        """
        Allow-list of top-level state keys an agent may see.

        Applied by the default :meth:`get_agent_state`. Any key not listed is
        removed, so a forgotten field cannot leak. ``None`` (default) sends everything.

        Args:
            player_id (int): The ID of the agent that receives the state.

        Returns:
            set[str] | None: Visible keys, or None for no masking.
        """
        return None

    def get_setup_payload(self) -> dict[str, Any]:
        """
        Returns metadata for initial agent setup (e.g., board size, config).

        Returns:
            Dict[str, Any]: The setup metadata.
        """
        return {}

    # --- Standardized Simulation Controls ---

    async def on_start_sim(self) -> None:
        """
        Called when a 'start_sim' action is triggered from the frontend.
        """
        self.state = GameState.RUNNING

    async def on_stop_sim(self) -> None:
        """
        Called when a 'stop_sim' action is triggered from the frontend.
        """
        self.state = GameState.LOBBY

    async def on_reset_sim(self) -> None:
        """
        Called when a 'reset_sim' action is triggered from the frontend.
        """
        self.state = GameState.LOBBY

    def load_map_data(self, map_data: dict[str, Any]) -> None:
        """
        Overridden by games with custom map level editors to load map structures.
        """
        pass

    # --- Standardized Map Operations ---

    def get_map_list(self) -> list[str]:
        """
        Natively lists all JSON map files inside the maps_dir folder.
        """
        if not os.path.exists(self.maps_dir):
            return []
        try:
            files = os.listdir(self.maps_dir)
            return sorted([f for f in files if f.endswith(".json")])
        except Exception:
            return []

    def load_map(self, filename: str) -> dict[str, Any] | None:
        """
        Loads a map's JSON dictionary from maps_dir.
        """
        if not filename.endswith(".json"):
            filename += ".json"
        path = os.path.join(self.maps_dir, filename)
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as f:
                import json
                return json.load(f)
        except Exception:
            return None

    def save_map(self, filename: str, map_data: dict[str, Any]) -> tuple[bool, str | None]:
        """
        Saves a map JSON structure inside maps_dir.
        """
        if not os.path.exists(self.maps_dir):
            try:
                os.makedirs(self.maps_dir)
            except Exception as e:
                return False, f"Could not create maps directory: {e}"

        if not filename.endswith(".json"):
            filename += ".json"
        path = os.path.join(self.maps_dir, filename)
        try:
            with open(path, "w", encoding="utf-8") as f:
                import json
                json.dump(map_data, f, indent=2)
            return True, None
        except Exception as e:
            return False, str(e)


class AIGameServer(GameInterface):
    """
    A FastAPI/Flask-style decorated game server application.
    Allows developers to register game and viewer hooks using function decorators.
    """

    def __init__(
        self,
        is_real_time: bool = False,
        fps: int = 30,
        maps_dir: str = "maps",
        static_dirs: Sequence[str] | None | _DefaultDirs = DEFAULT_STATIC_DIRS,
    ) -> None:
        """
        Initializes the decorated game server.
        """
        super().__init__(is_real_time=is_real_time, fps=fps, maps_dir=maps_dir, static_dirs=static_dirs)

        # Callback slots for decorators (named to avoid namespace conflicts with methods)
        self._connect_cb: Callable[[int], Coroutine[Any, Any, None]] | None = None
        self._disconnect_cb: Callable[[int], Coroutine[Any, Any, None]] | None = None
        self._handshake_cb: Callable[[int, dict[str, Any]], Coroutine[Any, Any, None]] | None = None
        self._action_cb: Callable[[int, dict[str, Any]], Coroutine[Any, Any, None]] | None = None
        self._tick_cb: Callable[[float], Coroutine[Any, Any, None]] | None = None
        self._get_state_cb: Callable[[], dict[str, Any]] | None = None
        self._agent_mask_cb: Callable[[int], set[str] | None] | None = None
        self._get_agent_state_cb: Callable[[int], dict[str, Any]] | None = None
        self._get_setup_cb: Callable[[], dict[str, Any]] | None = None
        self._start_cb: Callable[[], Coroutine[Any, Any, None]] | None = None
        self._stop_cb: Callable[[], Coroutine[Any, Any, None]] | None = None
        self._reset_cb: Callable[[], Coroutine[Any, Any, None]] | None = None
        self._load_map_cb: Callable[[dict[str, Any]], None] | None = None

    # --- Decorator Hook Registrations ---

    def on_connect(self, func):
        self._connect_cb = func
        return func

    def on_disconnect(self, func):
        self._disconnect_cb = func
        return func

    def on_player_handshake(self, func):
        self._handshake_cb = func
        return func

    def on_action(self, func):
        self._action_cb = func
        return func

    def on_tick(self, func):
        self._tick_cb = func
        return func

    def on_get_state(self, func):
        self._get_state_cb = func
        return func

    def on_get_agent_state(self, func):
        self._get_agent_state_cb = func
        return func

    def on_agent_mask(self, func):
        self._agent_mask_cb = func
        return func

    def on_get_setup(self, func):
        self._get_setup_cb = func
        return func

    def on_start(self, func):
        self._start_cb = func
        return func

    def on_stop(self, func):
        self._stop_cb = func
        return func

    def on_reset(self, func):
        self._reset_cb = func
        return func

    def on_load_map(self, func):
        self._load_map_cb = func
        return func

    # --- Callback Delegations (matching GameInterface) ---

    async def on_player_connect(self, player_id: int) -> None:
        if self._connect_cb:
            await self._connect_cb(player_id)

    async def on_player_disconnect(self, player_id: int) -> None:
        if self._disconnect_cb:
            await self._disconnect_cb(player_id)

    async def on_handshake(self, player_id: int, data: dict[str, Any]) -> None:
        if self._handshake_cb:
            await self._handshake_cb(player_id, data)
        else:
            await super().on_handshake(player_id, data)

    async def process_action(self, player_id: int, action: dict[str, Any]) -> None:
        if self._action_cb:
            await self._action_cb(player_id, action)

    async def tick(self, dt: float) -> None:
        if self._tick_cb:
            await self._tick_cb(dt)

    def get_state(self) -> dict[str, Any]:
        if self._get_state_cb:
            return self._get_state_cb()
        return {}

    def get_agent_state(self, player_id: int) -> dict[str, Any]:
        if self._get_agent_state_cb:
            return self._get_agent_state_cb(player_id)
        return super().get_agent_state(player_id)

    def agent_mask(self, player_id: int) -> set[str] | None:
        if self._agent_mask_cb:
            return self._agent_mask_cb(player_id)
        return super().agent_mask(player_id)

    def get_setup_payload(self) -> dict[str, Any]:
        if self._get_setup_cb:
            return self._get_setup_cb()
        return super().get_setup_payload()

    async def on_start_sim(self) -> None:
        if self._start_cb:
            await self._start_cb()
        else:
            await super().on_start_sim()

    async def on_stop_sim(self) -> None:
        if self._stop_cb:
            await self._stop_cb()
        else:
            await super().on_stop_sim()

    async def on_reset_sim(self) -> None:
        if self._reset_cb:
            await self._reset_cb()
        else:
            await super().on_reset_sim()

    def load_map_data(self, map_data: dict[str, Any]) -> None:
        if self._load_map_cb:
            self._load_map_cb(map_data)
        else:
            super().load_map_data(map_data)

    # --- Run Launcher ---

    def run(self, host: str = "0.0.0.0", port: int = 8765) -> None:
        """
        Directly starts the game server instance.
        """
        from .main import run_app
        run_app(self, host, port)
