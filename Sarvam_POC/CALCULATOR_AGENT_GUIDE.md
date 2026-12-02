# Calculator Agent: Team Guide

## What this project does

This project combines a natural-language chat interface with deterministic
arithmetic:

1. A user asks a question in the Streamlit chat UI.
2. Sarvam AI interprets the request and may ask to call a calculator tool.
3. The application validates that request and sends it to the LangGraph
   calculator.
4. LangGraph routes it to the matching Python operation.
5. The result is sent back to Sarvam, which can phrase a conversational reply.

Sarvam interprets the request; Python performs the arithmetic. LangGraph
controls which operation runs.

## Project files

| File | Purpose |
| --- | --- |
| `calculator_agent.py` | Defines the arithmetic tools, LangGraph workflow, Sarvam integration, and command-line interface. |
| `calculator_v2.py` | Adds finite-number validation, API/malformed-response handling, logging, and per-conversation chat memory. |
| `calculator_app.py` | Provides the Streamlit chat UI, using the v2 agent and a unique conversation ID per browser session. |
| `test_calculator_v2.py` | Tests arithmetic, validation, errors, malformed model responses, and conversation memory. |
| `requirements.txt` | Lists the Python packages used by the project. |
| `.env` | Holds local environment configuration, including the Sarvam API key. Keep secrets out of source control. |

## Calculator v2 improvements

The chat UI now uses `calculator_v2.py`; the original `calculator_agent.py`
remains available as the first version. V2 adds:

1. **Finite input validation:** Rejects non-numeric values, booleans, `NaN`,
   infinity, and non-finite arithmetic results.
2. **Error handling:** Reports unsupported operations, malformed tool arguments,
   malformed chat responses, and Sarvam API/network failures without exposing
   SDK error details to the chat user.
3. **Conversation memory:** Stores successful user/assistant turns separately
   for each conversation ID and clears them when the UI's **Clear chat** button
   is used. This memory is held in process and is lost when the Python process
   restarts.
4. **Logging:** Records selected calculator tools, execution durations, and
   validation, tool, and API errors. Configure Python logging in the application
   entry point to control where these records are written.
5. **Tests:** `test_calculator_v2.py` uses mocked Sarvam responses, so it tests
   tool-calling and memory behavior without making live API requests.

## Main components

### Imports and configuration

`load_dotenv()` loads environment variables from a local `.env` file. The
application reads `SARVAM_API_KEY` when it creates a Sarvam client. It reads
`SARVAM_MODEL` for the model name, defaulting to `sarvam-105b` when that setting
is absent.

The imports have these roles:

| Import | Role |
| --- | --- |
| `json` | Parses the JSON arguments included in a model-requested tool call. |
| `os` | Reads API configuration from environment variables. |
| `sys` | Reads command-line arguments for the calculator CLI. |
| `Any`, `TypedDict` | Describe function values and the graph state for static type checking. |
| `load_dotenv` | Loads local environment settings. |
| `tool` | Wraps Python functions as LangChain tools. |
| `convert_to_openai_tool` | Converts tool definitions to the schema used in Sarvam chat requests. |
| `StateGraph`, `START`, `END` | Build and mark the entry and exit of the LangGraph workflow. |
| `SarvamAI` | Creates the Sarvam API client. |

### `CalculatorState`

```python
class CalculatorState(TypedDict, total=False):
    operation: str
    left: int | float
    right: int | float
    result: str
    error: str
```

This is the type description for the dictionary shared by the graph nodes. It
names the operation, operands, and the result or error fields. `total=False`
means the keys are optional in a typed dictionary, so a node can return only the
fields it updates.

`TypedDict` is primarily a static typing aid; it does not validate values at
runtime. Runtime checks for model-provided arguments happen in
`respond_to_chat()`.

### Arithmetic tools

Each function decorated with `@tool` remains an arithmetic implementation and
also becomes a LangChain tool with a name, description, and input schema:

| Tool | Calculation |
| --- | --- |
| `addition` | `left + right` |
| `subtraction` | `left - right` |
| `multiplication` | `left * right` |
| `division` | `left / right` |

The division tool raises an error when the right operand is zero. These Python
functions do the calculations; the language model does not.

### Tool registry and Sarvam schemas

`_TOOLS` is a dictionary mapping each supported operation name to its LangChain
tool. It provides one place to look up valid operations and execute a selected
tool.

`_CHAT_TOOLS` converts those tools into the function schema Sarvam expects. The
schema tells the model each tool's name, description, and required arguments.
Creating or sending a schema does not execute the tool; it only makes the tool
available for the model to request.

`_CHAT_SYSTEM_PROMPT` tells Sarvam to use calculator tools for arithmetic, ask
for clarification when needed, and describe the supported operations for
unrelated requests.

## LangGraph workflow

### Graph nodes

The graph is created with `StateGraph(CalculatorState)`. Its nodes are:

| Node | Function | Responsibility |
| --- | --- | --- |
| `route` | `lambda state: state` | Passes the current state along unchanged so conditional routing can run. |
| `addition` | `_run_addition` | Runs the addition tool. |
| `subtraction` | `_run_subtraction` | Runs the subtraction tool. |
| `multiplication` | `_run_multiplication` | Runs the multiplication tool. |
| `division` | `_run_division` | Runs the division tool. |
| `invalid` | `_invalid_operation` | Returns an error for an unsupported operation. |

The operation-node functions are small wrappers around `_run_tool()`. This
keeps the graph's route-to-node mapping clear while sharing the common tool
execution and error-handling logic.

### Routing and execution

`_route_operation()` reads the operation name from the graph state. If that
name exists in `_TOOLS`, it returns the name; otherwise it returns `invalid`.
`add_conditional_edges()` maps that value to the corresponding graph node.
After the chosen node runs, an edge takes the graph to `END`.

```text
START -> route -> addition       -> END
                -> subtraction   -> END
                -> multiplication -> END
                -> division      -> END
                -> invalid       -> END
```

`_run_tool()` invokes the registered tool with the left and right operands,
converts expected execution failures into graph state, and formats whole-number
results without a trailing `.0`. The graph is compiled into
`calculator_agent`, which can be run with `.invoke(...)`.

### `calculate()`

`calculate(left, right, operation)` is the simple entry point for running an
operation through LangGraph. It rejects operation names that are not in the
registry, invokes the graph with the operands and operation, and returns either
the result text or an error message.

Example:

```python
calculate(100, 50, "addition")
```

returns `"150"`.

## Sarvam chat and tool calling

`respond_to_chat(conversation, client=None)` connects conversation messages to
the calculator workflow. The optional `client` is useful for tests; normal
application use creates a client from `SARVAM_API_KEY`.

The function follows this sequence:

1. **Prepare context.** Add `_CHAT_SYSTEM_PROMPT` to the supplied conversation.
2. **Ask Sarvam what to do.** Send the messages and `_CHAT_TOOLS` with
   `tool_choice="auto"`. Sarvam may return ordinary text or request one or more
   tool calls.
3. **Handle ordinary replies.** If there are no tool calls, return Sarvam's
   message directly.
4. **Validate and execute tool calls.** Parse the requested JSON arguments,
   check the tool name against `_TOOLS`, and require numeric operands. Then call
   `calculate()` so LangGraph routes the operation and Python computes the
   result.
5. **Return tool results to Sarvam.** Append a `tool` message containing the
   result and the matching tool-call ID.
6. **Ask for a final response.** Send the conversation again with the tool
   schemas and `tool_choice="none"`. The schemas are included because the
   history contains tool-call and tool-result messages; `none` prevents another
   tool invocation in this final response.

The assistant tool-call message must precede its corresponding tool-result
messages. Tool-call IDs link each result to the request that produced it.

The model's tool arguments are untrusted input. The code only allows registered
calculator tools and numeric operands; it does not execute arbitrary
model-selected functions.

## Streamlit chat UI

`calculator_app.py` renders the chat history from Streamlit session state. When
the user submits a new message, the UI adds it to the conversation and calls
`respond_to_chat()`. The returned reply is displayed and saved in session
state. The **Clear chat** button resets that conversation.

The Streamlit app is the conversational interface. Running
`calculator_agent.py` directly is a separate command-line interface and calls
`calculate()`; it does not start a Sarvam chat session.

## Configuration and running

Create a `.env` file in the project directory:

```dotenv
SARVAM_API_KEY=your_api_key
SARVAM_MODEL=sarvam-105b
```

Keep the real API key private. Do not paste it into source files, commits, or
team documentation.

Install the declared dependencies and start the chat UI:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run calculator_app.py
```

Run the v2 tests with:

```powershell
python -m unittest -v test_calculator_v2
```

To run a direct calculation from the command line:

```powershell
python calculator_agent.py addition 100 50
```

Without all three command-line arguments, the script prompts for an operation
and two numbers.

## Responsibilities at a glance

| Component | Responsibility |
| --- | --- |
| Python | Implements arithmetic and input checks. |
| `@tool` / LangChain | Describes callable functions and their input schemas. |
| Sarvam AI | Interprets chat and selects whether to request a calculator tool. |
| LangGraph | Routes a validated operation to the matching graph node. |
| Streamlit | Presents the chat interface and retains the conversation in the current session. |
| JSON | Carries structured tool arguments from the model response. |
