# Movie booking chatbot with Microsoft Agent Framework

This project includes a TypeScript browser chat UI and a Python API service hosting one Microsoft Agent Framework agent. Microsoft Agent Framework does not currently provide a TypeScript SDK, so the agent uses the documented Python Foundry integration.

When Foundry is configured, the agent has two tools: `search_demo_showtimes` and `create_demo_reservation`. Both use fictional in-memory data. The guided flow works without Foundry: search, choose a sample showtime, and confirm a simulated reservation. It does not contact BookMyShow, issue real tickets, or take payment.

## Prerequisites

- Node.js 22.18 or later
- Python 3.10 or later
- For natural-language AI tool use: Azure CLI signed in with `az login`, plus a Microsoft Foundry project and deployed chat model

## Configure and run

1. (Optional, for AI chat) Copy `.env.example` to `.env` and set `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_MODEL` to your Foundry project endpoint and deployment name.
2. Set up Python dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   py -m pip install -r requirements.txt
   ```

   For AI chat, also sign in with `az login`.

3. Install and build the TypeScript client:

   ```powershell
   npm install
   npm run build
   ```

4. Start the chat app:

   ```powershell
   npm run web
   ```

5. Open `http://127.0.0.1:8000` in your browser. Use **Start demo booking** to search and confirm a simulated reservation, or chat with the agent if Foundry is configured.

The `POST /chat` endpoint accepts a `message` and up to 12 prior user/assistant turns to provide conversational context. `npm start -- "message"` remains available as a command-line client.

The guided mock booking flow works without Foundry credentials. Natural-language agent chat and autonomous tool calls require `FOUNDRY_PROJECT_ENDPOINT` and a working Azure credential; without them, the `/chat` API returns an explicit configuration error. Demo inventory and reservations reset when the service restarts.
