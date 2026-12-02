export class GameClient {
  /**
   * Initializes the GameClient and connects to the framework.
   * @param {number} [port] - Port of the framework backend. Omit it when the page is served by
   *   the framework (or a proxy in front of it): the port of the page URL is used, and the
   *   scheme and default port follow the page (`wss` on HTTPS). Pass it only when the page
   *   is served from elsewhere.
   */
  constructor(port = undefined) {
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
   * Builds the WebSocket URL of the backend.
   * @param {number} [port] - Explicit backend port; omitted: the port of the page.
   * @returns {string} The `ws://` or `wss://` URL, matching the page scheme.
   */
  static wsUrl(port) {
    const { protocol, hostname, port: pagePort } = window.location;
    const scheme = protocol === "https:" ? "wss" : "ws";
    const host = hostname || "localhost";
    const chosen = port || pagePort || (protocol === "file:" ? 8765 : "");
    return `${scheme}://${host}${chosen ? ":" + chosen : ""}/ws`;
  }

  /**
   * Establishes the WebSocket connection.
   */
  connect() {
    this.ws = new WebSocket(GameClient.wsUrl(this.port));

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
