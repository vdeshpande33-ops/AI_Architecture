# Understanding the LangGraph + Sarvam AI Calculator Agent

This guide explains the calculator-agent code that combines Python, LangChain tools, LangGraph workflow orchestration, and Sarvam AI.

## 1. What are you building?

You are building an AI-powered calculator that understands natural-language questions and routes calculations to Python functions.

Example user request:

> What is 100 + 50?

The workflow is:

1. **User** asks a calculation question.
2. **Sarvam AI (LLM)** understands the request and selects the appropriate operation.
3. **Tool calling** identifies the calculator tool and its input arguments.
4. **LangGraph router** routes execution to the appropriate operation node.
5. **Python function** performs the calculation.
6. **Sarvam AI** turns the result into a natural-language response.

**Important:** Sarvam AI understands the request and chooses the operation. Python performs the actual calculation. LangGraph controls the execution path.

## 2. Understand the imports

```python
import json
import os
import sys
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from sarvamai import SarvamAI
```

| Import | Purpose |
|---|---|
| `json` | Reads tool arguments in JSON format. |
| `os` | Reads environment variables such as API keys. |
| `sys` | Reads command-line arguments. |
| `Any` | Allows a value to have any type in type hints. |
| `TypedDict` | Defines the expected structure of the graph state. |
| `load_dotenv` | Loads environment variables from a `.env` file. |
| `convert_to_openai_tool` | Converts LangChain tools into an OpenAI-compatible tool schema for the chat API. |
| `tool` | Decorator that converts Python functions into LangChain tool objects. |
| `StateGraph` | Creates the LangGraph workflow. |
| `START`, `END` | Mark the beginning and end of the graph. |
| `SarvamAI` | Creates a client for the Sarvam AI API. |

## 3. Understand the graph state: `CalculatorState`

```python
class CalculatorState(TypedDict, total=False):
    operation: str
    left: int | float
    right: int | float
    result: str
    error: str
```

This is a Python `TypedDict` class. It describes the fields that can be shared between LangGraph nodes.

For example, the initial state could be:

```python
state = {
    "operation": "addition",
    "left": 100,
    "right": 50
}
```

After execution, it may contain:

```python
{
    "operation": "addition",
    "left": 100,
    "right": 50,
    "result": "150",
    "error": ""
}
```

- `total=False` means that the dictionary does not have to contain every declared field.
- Nodes read values from the state and return updates to it.
- LangGraph passes the state through the workflow.

## 4. Understand the four calculator tools

Example:

```python
@tool
def addition(left: float, right: float) -> float:
    """Add two numbers."""
    return left + right
```

What each part means:

- `def addition`: Defines a normal Python function.
- `@tool`: Converts the function into a LangChain tool object.
- `left` and `right`: Input parameters.
- `float`: Type hints indicating that numeric values are expected.
- The docstring: Describes the tool and helps the model understand when to use it.
- `return`: Returns the calculated result.

The project defines four tools:

| Tool | Function | Calculation |
|---|---|---|
| Addition | `addition` | `left + right` |
| Subtraction | `subtraction` | `left - right` |
| Multiplication | `multiplication` | `left * right` |
| Division | `division` | `left / right` |

The division function also checks for division by zero:

```python
if right == 0:
    raise ValueError("Cannot divide by zero.")
```

This prevents an invalid division operation.

## 5. What is `_TOOLS`?

```python
_TOOLS = {
    "addition": addition,
    "subtraction": subtraction,
    "multiplication": multiplication,
    "division": division,
}
```

This dictionary is a **tool registry**. It stores the available tools by name.

For example:

```python
_TOOLS["addition"]
```

returns the addition tool object.

The registry makes it possible to select a tool dynamically:

```python
_TOOLS[operation].invoke({
    "left": 100,
    "right": 50
})
```

If `operation` is `"addition"`, the addition tool is executed.

## 6. What is `convert_to_openai_tool()`?

```python
_CHAT_TOOLS = [
    convert_to_openai_tool(calculator_tool)
    for calculator_tool in _TOOLS.values()
]
```

The calculator functions have been converted into LangChain tool objects. Sarvam's chat-completions API accepts tool definitions in an OpenAI-compatible format.

`convert_to_openai_tool()` converts each LangChain tool into that format.

Conceptually, the model receives a definition like:

```json
{
  "type": "function",
  "function": {
    "name": "addition",
    "description": "Add two numbers.",
    "parameters": {
      "type": "object",
      "properties": {
        "left": {"type": "number"},
        "right": {"type": "number"}
      },
      "required": ["left", "right"]
    }
  }
}
```

This tells the model:

- Which tools are available.
- What each tool does.
- Which arguments each tool requires.

**Important:** Converting a tool to a schema does not execute it. It only describes the tool to the model.

## 7. What is `_CHAT_SYSTEM_PROMPT`?

```python
_CHAT_SYSTEM_PROMPT = """You are a friendly calculator assistant.
Use the available calculator tools for arithmetic requests and never
calculate the result yourself."""
```

This is the system instruction sent to Sarvam AI. It defines the model's role and behavior.

In this project, the instructions tell the model to:

1. Use calculator tools for arithmetic.
2. Not calculate arithmetic results itself.
3. Ask a short follow-up question when the operation or numbers are unclear.
4. Explain which operations it supports when asked unrelated questions.

This is an example of prompt engineering.

## 8. Understand the LangGraph workflow

This is the central part of the LangGraph implementation.

### A. Create the graph

```python
_builder = StateGraph(CalculatorState)
```

This creates a graph builder. `CalculatorState` describes the shared state used by the workflow.

### B. Add the operation nodes

```python
_builder.add_node("addition", _run_addition)
_builder.add_node("subtraction", _run_subtraction)
_builder.add_node("multiplication", _run_multiplication)
_builder.add_node("division", _run_division)
_builder.add_node("invalid", _invalid_operation)
```

A node is a function that performs a task.

| Node | Responsibility |
|---|---|
| `addition` | Runs the addition tool. |
| `subtraction` | Runs the subtraction tool. |
| `multiplication` | Runs the multiplication tool. |
| `division` | Runs the division tool. |
| `invalid` | Handles unsupported operations. |

### C. Add the router node

```python
_builder.add_node("route", lambda state: state)
```

This creates a node named `route`. Its lambda function returns the state unchanged.

The node acts as the starting point for the conditional routing logic.

### D. Define the routing function

```python
def _route_operation(state: CalculatorState) -> str:
    operation = state.get("operation", "")
    return operation if operation in _TOOLS else "invalid"
```

The router checks the requested operation. If it is registered in `_TOOLS`, it returns that operation's name. Otherwise, it returns `"invalid"`.

For example, if the state contains:

```python
{
    "operation": "multiplication",
    "left": 10,
    "right": 5
}
```

the router returns:

```text
multiplication
```

### E. Add conditional edges

```python
_builder.add_conditional_edges(
    "route",
    _route_operation,
    {
        "addition": "addition",
        "subtraction": "subtraction",
        "multiplication": "multiplication",
        "division": "division",
        "invalid": "invalid",
    },
)
```

This tells LangGraph which node to execute based on the value returned by `_route_operation`.

For example, if the router returns `"multiplication"`, LangGraph moves to the multiplication node.

### F. Connect the start and end

```python
_builder.add_edge(START, "route")
```

The workflow starts at the route node.

```python
for operation in (*_TOOLS, "invalid"):
    _builder.add_edge(operation, END)
```

Each operation node, including the invalid-operation node, connects to the end of the graph.

### G. Compile the graph

```python
calculator_agent = _builder.compile()
```

This compiles the graph into an executable LangGraph application.

You can run it with:

```python
calculator_agent.invoke({
    "operation": "addition",
    "left": 10,
    "right": 20
})
```

### Graph structure

```text
START
  |
  v
ROUTE
  |
  +---- addition --------> END
  |
  +---- subtraction -----> END
  |
  +---- multiplication --> END
  |
  +---- division --------> END
  |
  +---- invalid ---------> END
```

## 9. What is `_run_tool()`?

```python
def _run_tool(state: CalculatorState, operation: str) -> CalculatorState:
    try:
        result = _TOOLS[operation].invoke(
            {"left": state["left"], "right": state["right"]}
        )
    except (ArithmeticError, KeyError, TypeError, ValueError) as error:
        return {"result": "", "error": str(error)}

    return {"result": str(result), "error": ""}
```

This is a reusable function. It avoids repeating the same tool-execution logic in four separate nodes.

For example:

```python
def _run_addition(state: CalculatorState) -> CalculatorState:
    return _run_tool(state, "addition")
```

```python
def _run_division(state: CalculatorState) -> CalculatorState:
    return _run_tool(state, "division")
```

The `.invoke()` method executes the selected LangChain tool.

The function catches common calculation and input errors and returns the result or error in the graph state.

The original code also converts whole-number float results, such as `6.0`, into `6` before returning them.

## 10. What is `calculate()`?

```python
def calculate(left: int | float, right: int | float, operation: str) -> str:
    if operation not in _TOOLS:
        return "Error: Choose addition, subtraction, multiplication, or division."

    state = calculator_agent.invoke({
        "left": left,
        "right": right,
        "operation": operation
    })

    if state.get("error"):
        return f"Error: {state['error']}"

    return state["result"]
```

This is the main interface for running a calculation through LangGraph.

It:

1. Checks whether the requested operation is supported.
2. Sends the input values to the graph.
3. Lets the graph route to the appropriate operation node.
4. Returns the result or an error message.

Example:

```python
calculate(100, 50, "addition")
```

Expected output:

```text
150
```

## 11. What is `respond_to_chat()`?

This function connects the calculator workflow to Sarvam AI. It turns the calculator into a conversational assistant.

### Step 1: Connect to Sarvam AI

```python
api_key = os.getenv("SARVAM_API_KEY")

client = SarvamAI(
    api_subscription_key=api_key
)
```

The function reads the API key from the environment and creates a Sarvam client if a client was not passed in.

Example `.env` file:

```text
SARVAM_API_KEY=your_api_key
SARVAM_MODEL=sarvam-105b
```

### Step 2: Send the conversation and tools to the LLM

```python
response = client.chat.completions(
    model=os.getenv("SARVAM_MODEL", "sarvam-105b"),
    messages=messages,
    tools=_CHAT_TOOLS,
    tool_choice="auto",
    temperature=0.1,
    max_tokens=300,
)
```

| Parameter | Purpose |
|---|---|
| `model` | Selects the Sarvam model. |
| `messages` | Sends the system instruction and conversation history. |
| `tools` | Supplies the available calculator tool definitions. |
| `tool_choice="auto"` | Lets the model decide whether to request a tool. |
| `temperature=0.1` | Requests relatively consistent responses. |
| `max_tokens=300` | Limits the response length. |

### Step 3: Identify the requested tool

```python
assistant_message = response.choices[0].message
tool_calls = assistant_message.tool_calls or []
```

Suppose the user asks:

> Multiply 20 by 5.

Sarvam may return a tool call requesting the multiplication tool with arguments like:

```json
{
  "name": "multiplication",
  "arguments": {
    "left": 20,
    "right": 5
  }
}
```

The model is requesting that the tool be executed. It has not executed your Python function itself.

### Step 4: Execute the requested tool

```python
arguments = json.loads(tool_call.function.arguments)

result = calculate(
    arguments["left"],
    arguments["right"],
    tool_name
)
```

The arguments are parsed from JSON and passed to `calculate()`.

The calculation then runs through LangGraph, which selects the multiplication node.

Result:

```text
100
```

The original code also validates that the tool name is registered and that both operands are numeric before execution.

### Step 5: Send the tool result back to Sarvam

```python
messages.append({
    "role": "tool",
    "tool_call_id": tool_call.id,
    "content": result,
})
```

The tool result is added to the conversation. The `tool_call_id` associates the result with the corresponding tool request.

### Step 6: Ask Sarvam for the final response

The code makes a second chat-completions request:

```python
final_response = client.chat.completions(
    model=os.getenv("SARVAM_MODEL", "sarvam-105b"),
    messages=messages,
    tools=_CHAT_TOOLS,
    tool_choice="none",
    temperature=0.1,
    max_tokens=300,
)
```

Here, `tool_choice="none"` prevents the model from requesting another tool during this final response.

Sarvam can now generate a natural-language response using the calculation result.

Example:

> 20 multiplied by 5 is 100.

This process is called a **tool-calling cycle**.

## 12. What is the main difference between all these components?

| Technology | Responsibility in this project |
|---|---|
| Python | Programming language used to implement the logic. |
| Python decorator `@tool` | Converts functions into LangChain tools. |
| LangChain | Provides tool abstractions and schemas. |
| LangGraph | Controls the workflow and routes operations. |
| Sarvam AI | Understands natural-language questions and selects tools. |
| JSON | Transfers structured tool arguments. |
| `StateGraph` | Defines the shared state and graph workflow. |

## 13. How to run the project

The original script supports direct calculator execution from the command line.

Examples:

```bash
python calculator_agent.py addition 10 20
python calculator_agent.py subtraction 20 5
python calculator_agent.py multiplication 10 5
python calculator_agent.py division 100 5
```

It also supports interactive input:

```bash
python calculator_agent.py
```

**Important:** The `__main__` section calls `calculate()` directly. It does not call `respond_to_chat()`. Therefore, running the script as written executes the calculator through LangGraph, but does not start the Sarvam-powered conversational chatbot.

To use the conversational flow, another part of your application must call `respond_to_chat()` and pass the conversation history.

## 14. Suggested improvements before production use

The current implementation is a useful learning POC. Consider these improvements before production deployment:

1. **Input validation:** Reject `NaN`, infinity, and invalid numeric inputs.
2. **Error handling:** Handle malformed tool calls, API failures, and unexpected response formats.
3. **Conversation memory:** Maintain conversation context across multiple user messages.
4. **Logging:** Record tool selection, execution time, and errors.
5. **Testing:** Test all four operations, division by zero, invalid operations, and malformed model responses.
6. **Security:** Keep API keys in environment variables or a secrets manager. Never commit `.env` files containing real credentials.

## 15. Recommended learning sequence

To understand the architecture clearly, learn and implement it in this order:

1. Python functions and dictionaries.
2. Python classes, objects, and decorators.
3. LangChain tools using `@tool`.
4. Tool schemas and function calling.
5. LangGraph state and nodes.
6. LangGraph conditional edges and routing.
7. Sarvam AI chat completions and tool calling.
8. Conversation memory, error handling, and testing.

**Recommended approach:** First build the calculator using only Python functions, `@tool`, and LangGraph. Then connect Sarvam AI. This makes it easier to distinguish tool execution from LLM-based tool selection.
