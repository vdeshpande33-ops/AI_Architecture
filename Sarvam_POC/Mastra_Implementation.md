# **1. Overall architecture**

**User / CLI**

Enters a calculation or follow-up question

**Mastra Agent**

calculatorAgent

Decides which calculator tool to invoke

**Sarvam AI**

LLM / reasoning

**Calculator tools**

Actual arithmetic

**Mastra Memory + LibSQL**

Stores conversation history for future requests

# **2. Understand the important components**

## **A. Imports — external libraries**

```
import { randomUUID } from 'node:crypto';
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { Agent } from '@mastra/core/agent';
import { Mastra } from '@mastra/core';
import { createTool } from '@mastra/core/tools';
import { LibSQLStore } from '@mastra/libsql';
import { Memory } from '@mastra/memory';
import { z } from 'zod';
```

What each library does:

| Library                     | Purpose                                  |
| --------------------------- | ---------------------------------------- |
| `@mastra/core`              | Creates and manages AI agents            |
| `@mastra/core/tools`        | Creates tools the agent can invoke       |
| `@mastra/memory`            | Manages conversation memory              |
| `@mastra/libsql`            | Stores data persistently                 |
| `@ai-sdk/openai-compatible` | Connects to OpenAI-compatible model APIs |
| `zod`                       | Validates input and output data          |
| `node:crypto`               | Generates unique IDs                     |

## **B. Sarvam AI connection**

```
const modelName = process.env.SARVAM_MODEL ?? 'sarvam-105b';

const sarvam = createOpenAICompatible({
  name: 'sarvam',
  apiKey: getSarvamApiKey,
  headers: {
    'api-subscription-key': process.env.SARVAM_API_KEY ?? '',
  },
  baseURL: 'https://api.sarvam.ai/v1',
});
```

Here you are connecting Sarvam AI through an OpenAI-compatible interface.

- `baseURL`: Sarvam API endpoint.
- `apiKey`: API authentication.
- `headers`: Additional subscription-key header.
- `modelName`: Model selected from the environment, with `sarvam-105b` as the fallback.

This allows Mastra to communicate with Sarvam using the AI SDK interface.

## **C. Zod — input validation**

```
const operandsSchema = z.object({
  left: z.number().finite(),
  right: z.number().finite(),
});
```

This defines the expected input structure.

For example:

Valid input

```
{
  "left": 100,
  "right": 50
}
```

Invalid input

```
{
  "left": "hundred",
  "right": 50
}
```

The schema requires finite JavaScript numbers, not strings, NaN or Infinity.

Zod validates the input before the calculator function processes it.

## **D. Calculator functions**

You have created four normal TypeScript functions:

```
calculateAddition(left, right)
calculateSubtraction(left, right)
calculateMultiplication(left, right)
calculateDivision(left, right)
```

For example:

```
export function calculateAddition(
  left: number,
  right: number
): number {
  validateOperands(left, right);
  return validateResult(left + right);
}
```

Notice something important:

**These functions are not AI functions.**

They are ordinary TypeScript functions that perform calculations. The AI decides when to call them.

## **E. What is&#x20;**`createTool()`**?**

This is one of the most important parts.

```
function createCalculatorTool(
  id: string,
  description: string,
  calculate: (left: number, right: number) => number,
) {
  return createTool({
    id,
    description,
    inputSchema: operandsSchema,
    outputSchema: z.number().finite(),
    execute: async ({ left, right }) => {
      const result = calculate(left, right);
      return result;
    },
  });
}
```

You are converting a normal function into an AI-callable tool.

Think about the difference:

| Normal function                 | AI tool                                       |
| ------------------------------- | --------------------------------------------- |
| Called directly by your code    | Can be selected by the agent                  |
| Requires explicit function call | Agent decides when to call                    |
| Input passed by developer       | Arguments supplied through model tool calling |
| Returns calculation             | Returns calculation to the agent              |

Your four tools are:

```
additionTool
subtractionTool
multiplicationTool
divisionTool
```

## **F. Creating the Mastra Agent**

```
export const calculatorAgent = new Agent({
  id: 'calculator-mastra-agent',
  name: 'Calculator Assistant',
  instructions: `You are a friendly calculator assistant...`,
  model: sarvam.chatModel(modelName),
  tools: {
    additionTool,
    subtractionTool,
    multiplicationTool,
    divisionTool,
  },
  memory: new Memory({
    options: {
      lastMessages: 20,
    },
  }),
});
```

This is where everything comes together.

An agent has four important things:

1. Identity – `id` and `name`.
2. Instructions – what the agent should do.
3. Model – Sarvam AI.
4. Tools – addition, subtraction, multiplication and division.

The agent decides which tool is suitable based on the user's question.

For example:

User: "Multiply 25 by 4."

The agent selects `multiplicationTool`, supplies `left = 25` and `right = 4`, and receives 100.

The model is not supposed to calculate the result itself; your instructions direct it to use the tool.

# **3. The most important improvement: Memory**

This section connects directly to your previous question about stateless and stateful applications.

```
memory: new Memory({
  options: {
    lastMessages: 20,
  },
}),
```

This tells Mastra to use conversation memory and retain up to the configured recent message history.

But where is this memory stored?

Here:

```
export const mastra = new Mastra({
  agents: { calculatorAgent },
  storage: new LibSQLStore({
    id: 'calculator-mastra-storage',
    url: process.env.CALCULATOR_DATABASE_URL
      ?? 'file:./calculator-mastra.db',
  }),
});
```

You are using LibSQL as persistent storage.



Important

&#x20;Unlike your earlier Python dictionary-based implementation, this design can preserve conversation data across application restarts, provided the LibSQL database is persistent and the memory configuration is correctly connected.



## **4. Resource ID vs Thread ID**

This is a very important concept in Mastra.

```
export interface ConversationAddress {
  resourceId: string;
  threadId: string;
}
```

Understand these two IDs:

| ID           | Meaning                                | Example  |
| ------------ | -------------------------------------- | -------- |
| `resourceId` | Identifies the user or memory owner    | user-101 |
| `threadId`   | Identifies one particular conversation | chat-001 |

Imagine one user starts three conversations.

**Resource ID: user-101**

One user

**Thread ID: chat-001**

Chat 1

**Thread ID: chat-002**

Chat 2

**Thread ID: chat-003**

Chat 3

The resource ID identifies whose memory it is. The thread ID separates individual conversations.

This is particularly useful when you build an ERP assistant where one employee may have separate conversations about procurement, HR and production.

## **5. How chat() works**

This is your main function:

```
export async function chat(
  message: string,
  conversation: ConversationAddress,
): Promise<string>
```

It accepts:

- `message`: User's question.
- `conversation`: Resource ID and thread ID.

Then:

```
const response = await calculatorAgent.generate(message, {
  memory: {
    resource: conversation.resourceId,
    thread: conversation.threadId,
  },
  maxSteps: 5,
});
```

This is the key instruction to Mastra:

- Retrieve the appropriate conversation memory.
- Use the specified resource.
- Continue the specified thread.
- Allow up to five model/tool execution steps.

The `maxSteps` limit helps control how many steps the agent can take during a request.

# **6. How this application is Stateful and Stateless**

Your application can be understood in two ways:

| Layer             | Behaviour                                             |
| ----------------- | ----------------------------------------------------- |
| `chat()` function | Can process each incoming request independently       |
| Sarvam model API  | Does not automatically remember previous API requests |
| Mastra Memory     | Retrieves previous conversation context               |
| LibSQL            | Persists memory between requests and restarts         |
| Thread ID         | Identifies which conversation to continue             |

So, even if your application runs as a stateless service, it can provide a stateful conversational experience using external memory.

# **7. Example execution**

Suppose the CLI starts with:

```
const resourceId = 'local-cli-user';
const threadId = randomUUID();
```

Now the user enters:

**Conversation example**

Same thread

**User**

Add 100 and 50.

**Assistant**

100 + 50 = 150.

**User**

Now subtract 20.

**Assistant**

150 − 20 = 130.

The second request uses the same `resourceId` and `threadId`. Mastra retrieves the relevant conversation history so the agent understands "subtract 20".

If you restart the application and pass the same thread ID again, it can resume the conversation from persistent storage.

# **8. A few improvements I recommend**

Your code is a good starting point. Before using it in a production application, I would address these points:

1. **Verify Mastra initialization:** Depending on the installed Mastra version, make sure the `LibSQLStore` instance is registered with the agent's memory configuration, not merely with the Mastra instance. Verify that `generate()` actually persists and retrieves memory.
2. **Verify Sarvam compatibility:** Confirm that the selected Sarvam model supports tool calling through the OpenAI-compatible interface.
3. **Check the API key configuration:** Your `getSarvamApiKey` function is passed as `apiKey`. Verify whether your installed AI SDK version expects a string or a function.
4. **Persist user identity securely:** In a deployed application, derive `resourceId` from authenticated user identity rather than trusting an ID supplied by the browser.
5. **Add conversation deletion:** Provide a function to delete a thread's stored history.
6. **Add logging and monitoring:** Record tool execution times, API failures and request IDs without logging API keys or sensitive user messages.