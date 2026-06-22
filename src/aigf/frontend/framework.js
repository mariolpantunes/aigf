export class GameClient {
  /**
   * Initializes the GameClient and connects to the framework.
   * @param {number} port - The port the framework backend is running on (default 8765).
   */
  constructor(port = 8765) {
    this.ws = null;
    this.port = port;
    this._onUpdate = null;
    this._onSetup = null;
    this._onAgentConnect = null;
    this._onAgentDisconnect = null;
    
    this.agents = [];
    this.gameState = "LOBBY";

    this.connect();
  }

  /**
   * Establishes the WebSocket connection.
   */
  connect() {
    const serverHost = window.location.hostname || "localhost";
    this.ws = new WebSocket(`ws://${serverHost}:${this.port}/ws`);

    this.ws.onopen = () => {
      console.log("Connected to AI Game Framework.");
      this.ws.send(JSON.stringify({ client: "frontend" }));
    };

    this.ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      
      if (data.type === "update") {
        this._handleFrameworkData(data._framework);
        const updateCb = this._onUpdate || (this.onUpdate !== this.constructor.prototype.onUpdate ? this.onUpdate : null);
        if (updateCb) updateCb(data);
      } else if (data.type === "setup") {
        const setupCb = this._onSetup || (this.onSetup !== this.constructor.prototype.onSetup ? this.onSetup : null);
        if (setupCb) setupCb(data);
      }
    };

    this.ws.onclose = () => {
      console.log("Disconnected from framework. Retrying in 2s...");
      setTimeout(() => this.connect(), 2000);
    };

    this.ws.onerror = (err) => {
      console.error("WebSocket error:", err);
    };
  }

  /**
   * Handles internal framework metadata (agents, game state).
   * @private
   */
  _handleFrameworkData(frameworkData) {
    if (!frameworkData) return;

    const newAgents = frameworkData.agents || [];
    const newState = frameworkData.state || "LOBBY";

    const connectCb = this._onAgentConnect || (this.onAgentConnect !== this.constructor.prototype.onAgentConnect ? this.onAgentConnect : null);
    const disconnectCb = this._onAgentDisconnect || (this.onAgentDisconnect !== this.constructor.prototype.onAgentDisconnect ? this.onAgentDisconnect : null);

    // Detect agent connections/disconnections
    newAgents.forEach(id => {
        if (!this.agents.includes(id)) {
            if (connectCb) connectCb(id);
        }
    });

    this.agents.forEach(id => {
        if (!newAgents.includes(id)) {
            if (disconnectCb) disconnectCb(id);
        }
    });

    this.agents = newAgents;
    this.gameState = newState;
  }

  /**
   * Registers a callback for update events.
   * Also supports legacy assignment syntax.
   */
  onUpdate(callback) {
    this._onUpdate = callback;
    return this;
  }

  /**
   * Registers a callback for setup events.
   * Also supports legacy assignment syntax.
   */
  onSetup(callback) {
    this._onSetup = callback;
    return this;
  }

  /**
   * Registers a callback for agent connections.
   * Also supports legacy assignment syntax.
   */
  onAgentConnect(callback) {
    this._onAgentConnect = callback;
    return this;
  }

  /**
   * Registers a callback for agent disconnections.
   * Also supports legacy assignment syntax.
   */
  onAgentDisconnect(callback) {
    this._onAgentDisconnect = callback;
    return this;
  }

  /**
   * Sends an action or command to the backend.
   * @param {Object} action - The JSON payload to send.
   */
  sendAction(action) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(action));
    }
  }

  /**
   * Utility to send a system command (e.g. START, RESET).
   * @param {string} cmd 
   */
  sendCommand(cmd) {
      this.sendAction({ command: cmd });
  }
}
