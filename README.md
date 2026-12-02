# <img src="assets/logo.svg" alt="logo" width="128" height="128" align="middle"> AI Game Framework (aigf)

[![PyPI - Version](https://img.shields.io/badge/pypi-v1.3.1-blue)](https://pypi.org/project/ai-game-framework)
[![Python Version](https://img.shields.io/badge/python-%3E%3D3.10-blue)](https://pypi.org/project/ai-game-framework)
[![GitHub License](https://img.shields.io/github/license/mariolpantunes/aigf)](LICENSE)
[![GitHub Pages](https://img.shields.io/badge/docs-GitHub_Pages-blue)](https://mariolpantunes.github.io/aigf/)

An elegant, high-performance, asynchronous Python library designed to streamline the development, testing, and optimization of AI agents in both real-time and discrete-time games. Detailed documentation is hosted on [GitHub Pages](https://mariolpantunes.github.io/aigf/).

Inspired by modern web micro-frameworks like **FastAPI** and **Flask**, `aigf` allows developers to build games using clean functional decorators or object-oriented classes. It bundles a fully integrated lightweight HTTP/WebSocket server that automatically serves custom visualizers along with packaged styling (`nord.css`) and client-side logic (`framework.js`).

---

## Features

1. **Lightweight & High Performance**: Utilizes `websockets` and async/await event loops to easily handle large volumes of concurrent agents (perfect for neuroevolution or RL optimization).
2. **Flexible API Models**:
   * **Decorated Hooks (`AIGameServer`)**: FastAPI/Flask style callbacks for connection, action, tick, and state-retrieval events.
   * **Class Inheritance (`GameInterface`)**: Rigid Object-Oriented structure for strict architectural isolation.
3. **Zero-Dependency Web Server**: Houses an integrated static asset server, letting developers serve a rich HTML/JS/CSS frontend directly from Python.
4. **Pre-packaged UI Ecosystem**: Standardized layout sheets (`nord.css`) and event handlers (`framework.js`) are packaged inside the wheel distribution and served natively.
5. **No Docker Required**: Run natively on host machines inside virtual environments.

---

## Installation

Add it directly to your game project's `requirements.txt`:

```text
ai-game-framework >= 1.3.0
```

Or install it directly from source/PyPI:

```bash
pip install .
```

---

## Hidden Information

`get_state()` is viewer-only. Each agent receives `GameInterface.get_agent_state(player_id)` instead. By default it is the viewer state filtered by `agent_mask(player_id)`,
an allow-list of top-level keys: a field that is not listed is never sent, so a forgotten field cannot leak (`None` sends everything). Games on grids can hide cells outside an observer's radius with `aigf.fog_grid`.

```python
class MyGame(GameInterface):
    def agent_mask(self, player_id):
        return {"my_ships", "scores", "valid_actions"}
```

---

## Viewer Connection

A viewer served by the framework must call `new GameClient()` with no port: it then connects to the host and port of the page (`wss` on HTTPS, no port on 80/443), so it works behind a proxy too. Pass a port, e.g. `new GameClient(8765)`, only when the page is served from elsewhere.

---

## Static Files

By default no files are served (pygame or any non-web frontend needs nothing). To serve a web viewer, list its folders:

```python
GameInterface(static_dirs=["viewer", "assets"])  # relative to the working directory, or absolute
```

With a list, the package assets (`/aigf/framework.js`, `/aigf/nord.css`) are served too.

---

## How it Works: Webpage Integration

The framework handles HTTP requests through a specialized static file server routing mechanism. 
When a web browser connects to the server (e.g. `http://localhost:8765/`):
1. **HTML Serving**: The server looks for an `index.html` in the folders listed in `static_dirs` and serves it as the root webpage. With the default `static_dirs=None` no files are served.
2. **Asset Bundling**: The custom HTML imports `/aigf/framework.js` or `/aigf/nord.css`.
3. **Automatic Routing**: The framework's internal path resolver interceptor (`find_static_file`) catches requests starting with `/aigf/` or `/framework/` and automatically serves (when `static_dirs` is set) the embedded assets bundled inside the pip package wheel. No Nginx, complex volume binds, or system-wide assets are required!

```javascript
// Inside your viewer/index.html
import { GameClient } from "/aigf/framework.js";

// Connects to the backend that served the page (same host and port; wss on HTTPS).
// Pass a port only when the page is served from elsewhere: new GameClient(8765).
const client = new GameClient();

client.onUpdate((state) => {
  // Renders the real-time game state coordinates on canvas
  console.log("Visualizer Update:", state);
});
```

---

## Quick Start: Decorated Game Server

Creating a game server is exceptionally quick. Register game loops and player interactions with function annotations:

```python
from aigf.interface import AIGameServer, GameState

# 1. Initialize a real-time server operating at 30 FPS
app = AIGameServer(is_real_time=True, fps=30)
players = {}

# 2. Player handshake connector
@app.on_connect
async def connect(player_id: int):
    players[player_id] = {"x": 400.0, "y": 300.0, "score": 0}
    if len(players) >= 2:
        app.state = GameState.RUNNING

# 3. Real-time game tick
@app.on_tick
async def tick(dt: float):
    for p in players.values():
        p["x"] += 10.0 * dt  # Move players slightly right

# 4. Action receiver hook
@app.on_action
async def action(player_id: int, act: dict):
    if act.get("cmd") == "jump":
        players[player_id]["y"] -= 50.0

# 5. Visualizer state builder
@app.on_get_state
def get_state() -> dict:
    return {"players": list(players.values())}

# 6. Launch the server
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8765)
```

---

## Interactive Examples

The package includes two fully functioning, high-quality sample games demonstrating the API:

### 1. Dino Jump (Real-Time Game)
Located in `examples/dino_jump/`. Mimics Chrome's offline dinosaur game.
* **Start Server**: `python3 examples/dino_jump/main.py`
* **Play in Browser**: Open `http://localhost:8765/` (press Space to jump).
* **Play in Terminal**: Run `python3 examples/dino_jump/manual_agent.py`.

### 2. Hangman (Discrete/Turn-Based Game)
Located in `examples/hangman/`. A turn-based word-discovery game with zero ticks.
* **Start Server**: `python3 examples/hangman/main.py`
* **Play in Browser**: Open `http://localhost:8765/` (click or type letters).
* **Play in Terminal**: Run `python3 examples/hangman/manual_agent.py`.

---

## Running Unit Tests
Validate code changes using unittest:
```bash
python3 -m unittest discover -s tests
```
The `GameClient.wsUrl` test needs Node.js only (no browser); `make test` runs both suites:
```bash
node --test tests/test_ws_url.mjs
```

---

## Generating Documentation
The codebase utilizes Google-style docstrings. Build documentation into standard HTML using `pdoc`:
```bash
pip install pdoc
PYTHONPATH=src pdoc --math -d google -o docs_out aigf
```

---

## Authors

* **Mário Antunes** - [mariolpantunes](https://github.com/mariolpantunes)

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
