import asyncio
import contextlib
import http.client
import json
import os
import sys
import tempfile
import unittest
from typing import Any
from unittest.mock import AsyncMock

import websockets

from aigf.interface import AIGameServer, GameState
from aigf.main import serve_game_instance, stop_game
from aigf.manager import ConnectionManager

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))


# ---- Helpers ----

async def recv_typed(ws, msg_type, timeout=2.0):
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            raise asyncio.TimeoutError(f"Timed out waiting for message type '{msg_type}'")
        msg = await asyncio.wait_for(ws.recv(), timeout=remaining)
        data = json.loads(msg)
        if data.get("type") == msg_type:
            return data


_port_counter = 28760

def get_next_port():
    global _port_counter
    _port_counter += 1
    return _port_counter


class UnifiedMockGame(AIGameServer):
    def __init__(self, is_real_time=False, fps=30, maps_dir="maps", tick_sleep=0.0):
        super().__init__(is_real_time=is_real_time, fps=fps, maps_dir=maps_dir)
        self.players = {}
        self.secret_word = "pipeline"
        self.guessed_letters = []
        self.remaining_lives = 6
        self.game_status = "RUNNING"
        self.ticks = 0
        self.loaded_maps = []
        self.tick_sleep = tick_sleep

        @self.on_connect
        async def _connect(pid):  # vulture: ignore
            self.players[pid] = f"Agent {pid}"
            if len(self.players) == 1:
                self.guessed_letters = []
                self.remaining_lives = 6
                self.game_status = "RUNNING"
                self.state = GameState.RUNNING

        @self.on_disconnect
        async def _disconnect(pid):  # vulture: ignore
            if pid in self.players:
                del self.players[pid]
            if not self.players:
                self.game_status = "LOBBY"
                self.state = GameState.LOBBY

        @self.on_action
        async def _action(pid, act):  # vulture: ignore
            cmd = act.get("action") or act.get("cmd") or ""
            if isinstance(cmd, str):
                cmd = cmd.lower()
                if cmd in ("reset", "reset_sim"):
                    self.guessed_letters = []
                    self.remaining_lives = 6
                    self.game_status = "RUNNING"
                    return
                if self.game_status != "RUNNING":
                    return
                if len(cmd) == 1 and cmd.isalpha():
                    self.guessed_letters.append(cmd)

        @self.on_tick
        async def _tick(dt):  # vulture: ignore
            self.ticks += 1
            if self.tick_sleep > 0:
                await asyncio.sleep(self.tick_sleep)

        @self.on_get_state
        def _state():  # vulture: ignore
            return {
                "masked_word": "".join([c if c in self.guessed_letters else "_" for c in self.secret_word]),
                "guessed_letters": list(self.guessed_letters),
                "remaining_lives": self.remaining_lives,
                "status": self.game_status,
                "secret_word": self.secret_word if self.game_status in ("WON", "LOST") else "",
                "ticks": self.ticks,
            }

        @self.on_get_setup
        def _setup():  # vulture: ignore
            return {"max_lives": 6}

    async def on_handshake(self, player_id, data):
        if data.get("name") == "EvilBot":
            raise ValueError("Handshake failed maliciously")
        await super().on_handshake(player_id, data)

    def load_map_data(self, map_data: dict[str, Any]) -> None:
        self.loaded_maps.append(map_data)


class SimpleGame(AIGameServer):
    def __init__(self):
        super().__init__(is_real_time=False)
        self._state_data = {"board": [1, 2, 3], "turn": 0}

        @self.on_connect
        async def _connect(pid):  # vulture: ignore
            pass

        @self.on_disconnect
        async def _disconnect(pid):  # vulture: ignore
            pass

        @self.on_action
        async def _action(pid, act):  # vulture: ignore
            self._state_data["turn"] += 1

        @self.on_get_state
        def _state():  # vulture: ignore
            return dict(self._state_data)


class TestAgentCommunication(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):  # vulture: ignore
        import aigf.main as main_mod
        main_mod.server = None
        main_mod.game_instance = None

        self.app = UnifiedMockGame()
        self.port = get_next_port()
        self.server_task = asyncio.create_task(serve_game_instance(self.app, "127.0.0.1", self.port))

        # Wait for server to start serving
        for _ in range(100):
            if main_mod.game_instance is self.app and main_mod.server and main_mod.server.is_serving():
                break
            await asyncio.sleep(0.005)

        if self.server_task.done():
            self.server_task.result()
        self.url = f"ws://127.0.0.1:{self.port}/ws"

    async def asyncTearDown(self):  # vulture: ignore
        await stop_game()
        import aigf.main as main_mod
        main_mod.server = None
        main_mod.game_instance = None
        with contextlib.suppress(Exception):
            await self.server_task

    async def test_agent_handshake_returns_setup(self):
        async with websockets.connect(self.url) as ws:
            await ws.send(json.dumps({"client": "agent", "name": "TestBot"}))
            setup = await recv_typed(ws, "setup")
            self.assertIn("player_id", setup)
            self.assertIsInstance(setup["player_id"], int)
            self.assertEqual(setup["max_lives"], 6)

    async def test_agent_receives_state_after_connect(self):
        async with websockets.connect(self.url) as ws:
            await ws.send(json.dumps({"client": "agent", "name": "TestBot"}))
            await recv_typed(ws, "setup")
            update = await recv_typed(ws, "update")
            self.assertIn("masked_word", update)
            self.assertIn("guessed_letters", update)

    async def test_agent_action_triggers_state_update(self):
        async with websockets.connect(self.url) as ws:
            await ws.send(json.dumps({"client": "agent", "name": "TestBot"}))
            await recv_typed(ws, "setup")
            await recv_typed(ws, "update")

            await ws.send(json.dumps({"action": "e"}))
            update = await recv_typed(ws, "update")
            self.assertIn("e", update["guessed_letters"])

    async def test_action_rejected_when_not_running(self):
        async with websockets.connect(self.url) as ws:
            await ws.send(json.dumps({"client": "agent", "name": "TestBot"}))
            await recv_typed(ws, "setup")
            await recv_typed(ws, "update")

            self.app.game_status = "WON"
            await ws.send(json.dumps({"action": "z"}))
            update = await recv_typed(ws, "update")
            self.assertNotIn("z", update["guessed_letters"])

    async def test_broadcast_to_all_agents_on_action(self):
        async with (
            websockets.connect(self.url) as ws1,
            websockets.connect(self.url) as ws2,
        ):
            await ws1.send(json.dumps({"client": "agent", "name": "Bot1"}))
            await recv_typed(ws1, "setup")
            await recv_typed(ws1, "update")

            await ws2.send(json.dumps({"client": "agent", "name": "Bot2"}))
            await recv_typed(ws2, "setup")
            await recv_typed(ws2, "update")

            # Consume connection update broadcast on ws1
            await recv_typed(ws1, "update")

            await ws1.send(json.dumps({"action": "s"}))
            u1 = await recv_typed(ws1, "update")
            u2 = await recv_typed(ws2, "update")

            self.assertIn("s", u1["guessed_letters"])
            self.assertIn("s", u2["guessed_letters"])

    async def test_agent_notified_on_peer_disconnect(self):
        ws1 = await websockets.connect(self.url)
        ws2 = await websockets.connect(self.url)
        try:
            await ws1.send(json.dumps({"client": "agent", "name": "Bot1"}))
            await recv_typed(ws1, "setup")
            await recv_typed(ws1, "update")

            await ws2.send(json.dumps({"client": "agent", "name": "Bot2"}))
            await recv_typed(ws2, "setup")
            await recv_typed(ws2, "update")

            await recv_typed(ws1, "update")

            await ws2.close()

            update = await recv_typed(ws1, "update", timeout=2.0)
            self.assertEqual(update["type"], "update")
        finally:
            with contextlib.suppress(Exception):
                await ws1.close()
            with contextlib.suppress(Exception):
                await ws2.close()

    async def test_sequential_player_ids(self):
        ids = []
        for i in range(3):
            async with websockets.connect(self.url) as ws:
                await ws.send(json.dumps({"client": "agent", "name": f"Bot{i}"}))
                setup = await recv_typed(ws, "setup")
                ids.append(setup["player_id"])
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids, sorted(ids))

    async def test_frontend_action_broadcasts_to_agents(self):
        async with (
            websockets.connect(self.url) as ws_agent,
            websockets.connect(self.url) as ws_front,
        ):
            await ws_agent.send(json.dumps({"client": "agent", "name": "Bot"}))
            await recv_typed(ws_agent, "setup")
            await recv_typed(ws_agent, "update")

            await ws_front.send(json.dumps({"client": "frontend"}))
            await recv_typed(ws_agent, "update")
            await recv_typed(ws_front, "update")

            await ws_front.send(json.dumps({"action": "some_custom_action"}))
            update = await recv_typed(ws_agent, "update", timeout=2.0)
            self.assertEqual(update["type"], "update")

    async def test_frontend_reset_sends_reset_to_agents(self):
        async with (
            websockets.connect(self.url) as ws_agent,
            websockets.connect(self.url) as ws_front,
        ):
            await ws_agent.send(json.dumps({"client": "agent", "name": "Bot"}))
            await recv_typed(ws_agent, "setup")
            await recv_typed(ws_agent, "update")

            await ws_front.send(json.dumps({"client": "frontend"}))
            await recv_typed(ws_agent, "update")
            await recv_typed(ws_front, "update")

            await ws_front.send(json.dumps({"action": "reset_sim"}))
            reset_msg = await recv_typed(ws_agent, "reset", timeout=2.0)
            self.assertEqual(reset_msg["type"], "reset")

    async def test_invalid_client_type_rejected(self):
        async with websockets.connect(self.url) as ws:
            await ws.send(json.dumps({"client": "unknown_type"}))
            try:
                await asyncio.wait_for(ws.recv(), timeout=2.0)
                self.fail("Should have been disconnected")
            except websockets.exceptions.ConnectionClosed as e:
                code = getattr(e, "code", None) or getattr(ws, "close_code", None)
                self.assertEqual(code, 1008)

    async def test_handshake_failure_does_not_leak_connection(self):
        import aigf.main as main_mod
        main_mod.server = None
        main_mod.game_instance = None

        game = UnifiedMockGame()
        port = get_next_port()
        server_task = asyncio.create_task(serve_game_instance(game, "127.0.0.1", port))

        # Wait for server to start serving
        for _ in range(100):
            if main_mod.game_instance is game and main_mod.server and main_mod.server.is_serving():
                break
            await asyncio.sleep(0.005)

        if server_task.done():
            server_task.result()

        try:
            url = f"ws://127.0.0.1:{port}/ws"
            async with websockets.connect(url) as ws:
                await ws.send(json.dumps({"client": "agent", "name": "EvilBot"}))
                with contextlib.suppress(Exception):
                    await ws.recv()

            self.assertIsNotNone(main_mod.manager)
            if main_mod.manager is not None:
                self.assertEqual(len(main_mod.manager.agent_wss), 0)
        finally:
            await stop_game()
            main_mod.server = None
            main_mod.game_instance = None
            with contextlib.suppress(Exception):
                await server_task

    async def test_load_map_resets_simulation_state(self):
        temp_dir = tempfile.mkdtemp()
        map_file = os.path.join(temp_dir, "test_map.json")
        with open(map_file, "w") as f:
            json.dump({"layout": []}, f)

        import aigf.main as main_mod
        main_mod.server = None
        main_mod.game_instance = None

        game = UnifiedMockGame(maps_dir=temp_dir)
        port = get_next_port()
        server_task = asyncio.create_task(serve_game_instance(game, "127.0.0.1", port))

        # Wait for server to start serving
        for _ in range(100):
            if main_mod.game_instance is game and main_mod.server and main_mod.server.is_serving():
                break
            await asyncio.sleep(0.005)

        if server_task.done():
            server_task.result()

        try:
            url = f"ws://127.0.0.1:{port}/ws"
            async with websockets.connect(url) as ws:
                await ws.send(json.dumps({"client": "frontend"}))
                game.state = GameState.RUNNING

                await ws.send(json.dumps({"action": "load_map", "filename": "test_map.json"}))

                # Poll state change instead of hardcoded sleep
                for _ in range(100):
                    if game.state == GameState.LOBBY:
                        break
                    await asyncio.sleep(0.005)

                self.assertEqual(game.state, GameState.LOBBY)
        finally:
            await stop_game()
            main_mod.server = None
            main_mod.game_instance = None
            with contextlib.suppress(Exception):
                await server_task
            with contextlib.suppress(Exception):
                os.remove(map_file)
                os.rmdir(temp_dir)

    async def test_real_time_loop_maintains_fps(self):
        import aigf.main as main_mod
        main_mod.server = None
        main_mod.game_instance = None

        game = UnifiedMockGame(is_real_time=True, fps=10, tick_sleep=0.04)
        game.state = GameState.RUNNING

        sleep_calls = []
        original_sleep = asyncio.sleep

        async def mock_sleep(delay, result=None):
            sleep_calls.append(delay)
            await original_sleep(delay, result)

        port = get_next_port()
        server_task = asyncio.create_task(serve_game_instance(game, "127.0.0.1", port))

        # Wait for server to start serving
        for _ in range(100):
            if main_mod.game_instance is game and main_mod.server and main_mod.server.is_serving():
                break
            await asyncio.sleep(0.005)

        if server_task.done():
            server_task.result()

        import unittest.mock as mock
        with mock.patch("asyncio.sleep", new=mock_sleep):
            await original_sleep(0.4)

        try:
            self.assertTrue(len(sleep_calls) >= 2)
            for s in sleep_calls:
                self.assertTrue(0.03 <= s <= 0.09, f"Expected sleep around 0.06s, got {s}")
        finally:
            await stop_game()
            main_mod.server = None
            main_mod.game_instance = None
            with contextlib.suppress(Exception):
                await server_task


class TestAgentManagerUnit(unittest.IsolatedAsyncioTestCase):
    async def test_broadcast_agents_sends_game_state(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        agents = [AsyncMock() for _ in range(4)]
        for a in agents:
            await mgr.connect_agent(a)

        await mgr.broadcast_agents()

        for a in agents:
            self.assertEqual(a.send.call_count, 1)
            payload = json.loads(a.send.call_args[0][0])
            self.assertEqual(payload["type"], "update")
            self.assertEqual(payload["board"], [1, 2, 3])
            self.assertEqual(payload["turn"], 0)

    async def test_broadcast_agents_no_framework_metadata(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        ws = AsyncMock()
        await mgr.connect_agent(ws)

        await mgr.broadcast_agents()

        payload = json.loads(ws.send.call_args[0][0])
        self.assertNotIn("_framework", payload)

    async def test_broadcast_frontend_includes_framework_metadata(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        ws_front = AsyncMock()
        ws_agent = AsyncMock()

        await mgr.connect_agent(ws_agent)
        await mgr.connect_frontend(ws_front)

        ws_front.send.reset_mock()
        await mgr.broadcast_frontend()

        payload = json.loads(ws_front.send.call_args[0][0])
        fw = payload["_framework"]
        self.assertIn(1, fw["agents"])
        self.assertEqual(fw["state"], "LOBBY")
        self.assertIsInstance(fw["maps"], list)

    async def test_broadcast_all_reaches_everyone(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        ws_front = AsyncMock()
        ws_a1 = AsyncMock()
        ws_a2 = AsyncMock()

        await mgr.connect_frontend(ws_front)
        await mgr.connect_agent(ws_a1)
        await mgr.connect_agent(ws_a2)

        for ws in [ws_front, ws_a1, ws_a2]:
            ws.send.reset_mock()

        await mgr.broadcast_all()

        for ws in [ws_front, ws_a1, ws_a2]:
            self.assertEqual(ws.send.call_count, 1)

    async def test_send_agent_state_targets_single_agent(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        ws1 = AsyncMock()
        ws2 = AsyncMock()

        id1 = await mgr.connect_agent(ws1)
        _ = await mgr.connect_agent(ws2)

        ws1.send.reset_mock()
        ws2.send.reset_mock()

        await mgr.send_agent_state(id1, {"custom": "data"})

        self.assertEqual(ws1.send.call_count, 1)
        self.assertEqual(ws2.send.call_count, 0)

        payload = json.loads(ws1.send.call_args[0][0])
        self.assertEqual(payload["type"], "update")
        self.assertEqual(payload["custom"], "data")

    async def test_broadcast_skips_disconnected_agents(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        ws1 = AsyncMock()
        ws2 = AsyncMock()

        id1 = await mgr.connect_agent(ws1)
        _ = await mgr.connect_agent(ws2)

        await mgr.disconnect_agent(id1)

        ws1.send.reset_mock()
        ws2.send.reset_mock()

        await mgr.broadcast_agents()

        self.assertEqual(ws1.send.call_count, 0)
        self.assertEqual(ws2.send.call_count, 1)

    async def test_broadcast_resilient_to_broken_socket(self):
        game = SimpleGame()
        mgr = ConnectionManager(game)

        ws_good1 = AsyncMock()
        ws_broken = AsyncMock()
        ws_broken.send.side_effect = Exception("Connection reset")
        ws_good2 = AsyncMock()

        await mgr.connect_agent(ws_good1)
        await mgr.connect_agent(ws_broken)
        await mgr.connect_agent(ws_good2)

        await mgr.broadcast_agents()

        self.assertEqual(ws_good1.send.call_count, 1)
        self.assertEqual(ws_good2.send.call_count, 1)


class TestStaticFileUnit(unittest.TestCase):
    def test_find_static_file_prevents_partial_prefix_traversal(self):
        import shutil
        import tempfile
        from unittest.mock import patch

        from aigf.main import find_static_file

        tmp_dir = tempfile.mkdtemp()
        app_dir = os.path.join(tmp_dir, "app")
        sibling_dir = os.path.join(tmp_dir, "app-sibling")

        os.mkdir(app_dir)
        os.mkdir(sibling_dir)

        secret_file = os.path.join(sibling_dir, "secret.txt")
        with open(secret_file, "w") as f:
            f.write("classified info")

        try:
            with patch("os.getcwd", return_value=app_dir):
                result = find_static_file("../app-sibling/secret.txt")
                self.assertIsNone(result)
        finally:
            shutil.rmtree(tmp_dir)

    def test_find_static_file_does_not_serve_project_root(self):
        import shutil
        import tempfile
        from unittest.mock import patch

        from aigf.main import find_static_file

        root = tempfile.mkdtemp()
        os.mkdir(os.path.join(root, "viewer"))
        for name in ("pyproject.toml", ".env"):
            with open(os.path.join(root, name), "w") as f:
                f.write("secret")
        with open(os.path.join(root, "viewer", "index.html"), "w") as f:
            f.write("ok")
        try:
            with patch("os.getcwd", return_value=root):
                self.assertIsNone(find_static_file("/pyproject.toml"))
                self.assertIsNone(find_static_file("/.env"))
                self.assertEqual(find_static_file("/index.html"), os.path.join(root, "viewer", "index.html"))
        finally:
            shutil.rmtree(root)

    def test_explicit_static_dirs(self):
        import shutil
        import tempfile
        from unittest.mock import patch

        from aigf.main import find_static_file

        root = tempfile.mkdtemp()
        os.mkdir(os.path.join(root, "web"))
        os.mkdir(os.path.join(root, "viewer"))
        for d in ("web", "viewer"):
            with open(os.path.join(root, d, "index.html"), "w") as f:
                f.write(d)
        try:
            with patch("os.getcwd", return_value=root):
                self.assertEqual(find_static_file("/index.html", ["web"]), os.path.join(root, "web", "index.html"))
                self.assertIsNone(find_static_file("/../viewer/index.html", ["web"]))
        finally:
            shutil.rmtree(root)


class TestStaticDisabled(unittest.IsolatedAsyncioTestCase):
    async def _get(self, game, path):
        port = 8999
        task = asyncio.create_task(serve_game_instance(game, "127.0.0.1", port))
        await asyncio.sleep(0.3)
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port)
            await asyncio.to_thread(conn.request, "GET", path)
            resp = await asyncio.to_thread(conn.getresponse)
            return resp.status
        finally:
            await stop_game()
            task.cancel()

    async def test_none_serves_nothing(self):
        from aigf.interface import AIGameServer
        self.assertEqual(await self._get(AIGameServer(static_dirs=None), "/aigf/framework.js"), 426)

    async def test_default_serves_package_assets(self):
        from aigf.interface import AIGameServer
        self.assertEqual(await self._get(AIGameServer(), "/aigf/framework.js"), 200)
