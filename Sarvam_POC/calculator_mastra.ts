import { randomUUID } from 'node:crypto';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline/promises';
import { stdin, stdout } from 'node:process';
import { pathToFileURL } from 'node:url';

import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { Agent } from '@mastra/core/agent';
import { Mastra } from '@mastra/core';
import { createTool } from '@mastra/core/tools';
import { LibSQLStore } from '@mastra/libsql';
import { Memory } from '@mastra/memory';
import 'dotenv/config';
import { z } from 'zod';

function getSarvamApiKey(): string {
  const apiKey = process.env.SARVAM_API_KEY;
  if (!apiKey) {
    throw new Error('SARVAM_API_KEY is missing. Add it to your .env file.');
  }
  return apiKey;
}

const modelName = process.env.SARVAM_MODEL ?? 'sarvam-105b';
const sarvam = createOpenAICompatible({
  name: 'sarvam',
  apiKey: getSarvamApiKey,
  headers: {
    'api-subscription-key': process.env.SARVAM_API_KEY ?? '',
  },
  baseURL: 'https://api.sarvam.ai/v1',
});

const operandsSchema = z.object({
  left: z.number().finite(),
  right: z.number().finite(),
});

function validateOperands(left: number, right: number): void {
  operandsSchema.parse({ left, right });
}

function validateResult(result: number): number {
  if (!Number.isFinite(result)) {
    throw new RangeError('The result must be a finite number.');
  }
  return result;
}

export function calculateAddition(left: number, right: number): number {
  validateOperands(left, right);
  return validateResult(left + right);
}

export function calculateSubtraction(left: number, right: number): number {
  validateOperands(left, right);
  return validateResult(left - right);
}

export function calculateMultiplication(left: number, right: number): number {
  validateOperands(left, right);
  return validateResult(left * right);
}

export function calculateDivision(left: number, right: number): number {
  validateOperands(left, right);
  if (right === 0) {
    throw new RangeError('Cannot divide by zero.');
  }
  return validateResult(left / right);
}

function logToolStart(operation: string): number {
  console.info(`Calculator tool selected: ${operation}`);
  return performance.now();
}

function logToolSuccess(operation: string, startedAt: number): void {
  console.info(
    `Calculator tool completed: operation=${operation} duration_ms=${(
      performance.now() - startedAt
    ).toFixed(2)}`,
  );
}

function logToolFailure(operation: string, startedAt: number, error: unknown): void {
  console.error(
    `Calculator tool failed: operation=${operation} duration_ms=${(
      performance.now() - startedAt
    ).toFixed(2)} error=${error instanceof Error ? error.message : 'Unknown error'}`,
  );
}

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
      const startedAt = logToolStart(id);
      try {
        const result = calculate(left, right);
        logToolSuccess(id, startedAt);
        return result;
      } catch (error) {
        logToolFailure(id, startedAt, error);
        throw error;
      }
    },
  });
}

export const additionTool = createCalculatorTool(
  'addition',
  'Add two finite numbers.',
  calculateAddition,
);

export const subtractionTool = createCalculatorTool(
  'subtraction',
  'Subtract the right number from the left number.',
  calculateSubtraction,
);

export const multiplicationTool = createCalculatorTool(
  'multiplication',
  'Multiply two finite numbers.',
  calculateMultiplication,
);

export const divisionTool = createCalculatorTool(
  'division',
  'Divide the left number by the right number. The divisor cannot be zero.',
  calculateDivision,
);

export const calculatorAgent = new Agent({
  id: 'calculator-mastra-agent',
  name: 'Calculator Assistant',
  instructions: `You are a friendly calculator assistant. Use the available
calculator tools for arithmetic requests and never calculate the result yourself.
If an operation or its numbers are unclear, ask a short follow-up question instead
of guessing. For unrelated requests, explain that you support addition,
subtraction, multiplication, and division.`,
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

// LibSQL gives Mastra's thread/resource memory durable storage across restarts.
export const mastra = new Mastra({
  agents: { calculatorAgent },
  storage: new LibSQLStore({
    id: 'calculator-mastra-storage',
    url: process.env.CALCULATOR_DATABASE_URL ?? 'file:./calculator-mastra.db',
  }),
});

export interface ConversationAddress {
  /** Use the authenticated user's stable ID in a deployed application. */
  resourceId: string;
  /** Use a unique ID for each separate conversation/thread. */
  threadId: string;
}

export async function chat(
  message: string,
  conversation: ConversationAddress,
): Promise<string> {
  if (!message.trim()) {
    throw new TypeError('Message cannot be empty.');
  }
  if (!conversation.resourceId.trim() || !conversation.threadId.trim()) {
    throw new TypeError('Both resourceId and threadId are required for memory.');
  }

  try {
    getSarvamApiKey();
    const response = await calculatorAgent.generate(message, {
      memory: {
        resource: conversation.resourceId,
        thread: conversation.threadId,
      },
      maxSteps: 5,
    });
    if (!response.text.trim()) {
      throw new Error('The model returned an empty response.');
    }
    return response.text;
  } catch (error) {
    console.error(
      `Calculator agent request failed: ${
        error instanceof Error ? error.constructor.name : 'Unknown error'
      }`,
    );
    throw new Error(
      'The calculator assistant could not complete the request. Check the Sarvam API configuration or connection and try again.',
      { cause: error },
    );
  }
}

async function runCli(): Promise<void> {
  const prompt = createInterface({ input: stdin, output: stdout });
  const resourceId = process.env.CALCULATOR_USER_ID ?? 'local-cli-user';
  const threadId = process.argv[2] ?? randomUUID();

  console.info(`Calculator chat ready. Conversation ID: ${threadId}`);
  console.info('Enter /exit to quit. Reuse this ID to resume this conversation.');

  try {
    while (true) {
      const message = (await prompt.question('You: ')).trim();
      if (message.toLowerCase() === '/exit') {
        break;
      }
      if (!message) {
        continue;
      }

      try {
        console.info(`Assistant: ${await chat(message, { resourceId, threadId })}`);
      } catch (error) {
        console.error(
          error instanceof Error ? error.message : 'Unexpected calculator error.',
        );
      }
    }
  } finally {
    prompt.close();
  }
}

if (
  process.argv[1] &&
  import.meta.url === pathToFileURL(resolve(process.argv[1])).href
) {
  await runCli();
}
