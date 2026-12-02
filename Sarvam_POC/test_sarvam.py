
import os
import psycopg2
from itertools import combinations
from dotenv import load_dotenv
from sarvamai import SarvamAI
from semantic_schema import SCHEMA

load_dotenv()

api_key = os.getenv("SARVAM_API_KEY")
if not api_key:
    raise ValueError("Sarvam API key not found")

client = SarvamAI(api_subscription_key=api_key)

# ---------------------------------------------------------------------------
# Build system prompt from semantic schema
# ---------------------------------------------------------------------------
def build_system_prompt(schema: dict) -> str:
    cols = "\n".join(
        f"  - {col}: {desc}" for col, desc in schema["columns"].items()
    )
    metrics = "\n".join(
        f"  - {m}: {expr}" for m, expr in schema["metrics"].items()
    )
    rules = "\n".join(f"  - {r}" for r in schema["rules"])

    return f"""You are a SQL expert. Generate a single, executable PostgreSQL SELECT query.

Schema: {schema["schema"]}.{schema["view"]}
Description: {schema["description"]}
Grain: {", ".join(schema["grain"])}

Columns:
{cols}

Metrics:
{metrics}

Rules:
{rules}

Return ONLY valid SQL — no explanation, no markdown fences, no extra text."""


# ---------------------------------------------------------------------------
# Generate all permutation/combination questions from schema
# ---------------------------------------------------------------------------
def generate_questions() -> list[str]:
    dimensions = ["product", "customer", "year", "month"]
    metrics = [
        "total revenue",
        "total quantity sold",
        "total revenue and quantity sold",
    ]
    # Sample filter values to also vary filter combinations
    filters = [
        None,
        "for year 2023",
        "for year 2024",
        "for month January",
        "for month March",
        "for year 2023 and month June",
    ]

    questions = []

    # --- Group-by dimension combinations × metrics × filters ---
    for r in range(1, len(dimensions) + 1):
        for dim_combo in combinations(dimensions, r):
            dim_str = " and ".join(dim_combo)
            for metric in metrics:
                for f in filters:
                    if f:
                        q = f"What is the {metric} per {dim_str} {f}?"
                    else:
                        q = f"What is the {metric} per {dim_str}?"
                    questions.append(q)

    # --- Top-N questions ---
    for metric in ["revenue", "quantity sold"]:
        for dim in dimensions:
            questions.append(f"Which {dim} has the highest {metric}?")
            questions.append(f"What are the top 3 {dim}s by {metric}?")

    # --- Overall totals (no group-by) ---
    for metric in metrics:
        questions.append(f"What is the overall {metric}?")
        for f in filters:
            if f:
                questions.append(f"What is the overall {metric} {f}?")

    return questions


# ---------------------------------------------------------------------------
# Helper: generate SQL via Sarvam AI
# ---------------------------------------------------------------------------
def generate_sql(question: str) -> str:
    response = client.chat.completions(
        model="sarvam-105b",
        messages=[
            {"role": "system", "content": build_system_prompt(SCHEMA)},
            {"role": "user", "content": question},
        ],
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("Sarvam AI returned an empty response — please retry.")
    return content.strip()


# ---------------------------------------------------------------------------
# Helper: run SQL against PostgreSQL and print results
# ---------------------------------------------------------------------------
def run_query(sql: str):
    conn = psycopg2.connect(
        host="localhost",
        port=5432,
        dbname="Sarvam_POC",
        user="postgres",
        password="postgres",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            col_names = [desc[0] for desc in cur.description]
        print(" | ".join(col_names))
        print("-" * 60)
        for row in rows:
            print(" | ".join(str(v) for v in row))
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Run all questions
# ---------------------------------------------------------------------------
questions = generate_questions()
print(f"Total questions generated: {len(questions)}\n")

for i, question in enumerate(questions, 1):
    print(f"\n{'='*60}")
    print(f"[{i}/{len(questions)}] {question}")
    print("="*60)
    try:
        sql = generate_sql(question)
        print(f"Generated SQL:\n{sql}\n")
        print("Results:")
        run_query(sql)
    except Exception as e:
        print(f"ERROR: {e}")
