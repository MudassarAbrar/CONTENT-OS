# Agentic AI — Course Lab Slides (Labs 1–4, 6–10)

> **Source Decks Included:** `Slides_Lab1.pdf`, `lab2-slides.pdf`, `lab3-slides-deck.pdf`, `lab4-slides-deck.pdf`, `lab6-slides-deck.pdf`, `lab7-slides-deck.pdf`, `lab8-slides-deck.pdf`, `lab9-slides-deck.pdf`, `lab10-slides-deck.pdf`  
> *(Note: Lab 5 is not present in the notebook sources.)*

---

## Table of Contents

1. [Lab 1 — LLMs, Tool Calling, Harnesses & Building the Agent Loop](#lab-1--llms-tool-calling-harnesses--building-the-agent-loop)
2. [Lab 2 — Messages, `BaseChatModel`, `init_chat_model` & `create_agent`](#lab-2--messages-basechatmodel-init_chat_model--create_agent)
3. [Lab 3 — Models, LangGraph `StateGraph`, State, Reducers & Conditional Workflows](#lab-3--models-langgraph-stategraph-state-reducers--conditional-workflows)
4. [Lab 4 — `@tool`, `bind_tools`, `ToolNode`, Failure Modes & Structured Output](#lab-4--tool-bind_tools-toolnode-failure-modes--structured-output)
5. [Lab 6 — Short-Term Memory (Checkpointers) & Streaming](#lab-6--short-term-memory-checkpointers--streaming)
6. [Lab 7 — Model Context Protocol (MCP) & `MCPAdapter`](#lab-7--model-context-protocol-mcp--mcpadapter)
7. [Lab 8 — Middleware, Observability (LangSmith), HITL & Long-Term Memory (Store)](#lab-8--middleware-observability-langsmith-hitl--long-term-memory-store)
8. [Lab 9 — RAG, CRAG, Self-RAG, Agentic RAG & Deep Agents](#lab-9--rag-crag-self-rag-agentic-rag--deep-agents)
9. [Lab 10 — Deep Agents, Context Engineering, Multi-Agent Patterns, Guardrails & Evals](#lab-10--deep-agents-context-engineering-multi-agent-patterns-guardrails--evals)

---

## Lab 1 — LLMs, Tool Calling, Harnesses & Building the Agent Loop

*Source: `Slides_Lab1.pdf` (Artificial Intelligence - PUCIT)*

### What is an LLM?

* **LLM** stands for **Large Language Model**.
* Think of it as a program that has read an enormous amount of text—books, websites, code, articles—and learned the *patterns* in how words, sentences, and ideas fit together.
* It doesn't "know" facts the way a database does. Instead, it works by **predicting the next most likely word**, one at a time, based on everything it has seen and everything you've typed so far.
* Under the hood, these models are built using **neural networks** (specifically an architecture called the **Transformer**), but for this course, you just need to know **what it does:** takes text in, predicts text out.
* Core engine behind tools such as **Google Gemini, ChatGPT, and Anthropic Claude**.

### Under the Hood: What an LLM Really Does

Text is split into **tokens** (a word, part of a word, or a single character). The model repeats:

```text
f(tokens_in) → sample one token → append it → repeat
```

It is a **pure function** (no hidden state, no side effects, output depends only on input):

| Property | What it means for you |
| --- | --- |
| **Stateless** | There is no session on the server. **You re-send the entire conversation history on every request.** |
| **Stochastic** | Same input can give different output. |
| **Token-in / token-out** | All an LLM does is predict the next token with the knowledge base built during training, nothing else. |

#### Single Request Example (`google-genai`)

```python
!pip install google-genai
from google import genai

# 1. Initialize the client
client = genai.Client(api_key="...")

# 2. Make a single request (no history, no tools)
response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents="Don't forget this: We are CS Students"
)

# 3. Print the answer
print(response.text)
```

### Tool / Function Calling

* **Tool calling** (also called **function calling**) is a **structured mechanism** that lets an LLM **request** that a specific piece of software be run.
* The model emits a machine-readable request naming the function and its arguments — and **your application executes it**, then returns the result to the model.
* This is how an AI system gains access to **live data** (today's weather, a database row) and **actions with real effects** (send an email, write a file, run a search).

```json
{
  "name": "get_weather",
  "arguments": { "city": "Lahore", "units": "celsius" }
}
```

> **The model did not call anything.** It *wrote a request.* Your code decides whether to honour it.

### What is a Harness?

A **harness** (or agent framework) is the **wrapper code** that sits around the LLM to manage its execution. Since the model cannot *execute* anything itself, the harness gives the model **access to tools**, parses its requested actions, runs your code, and feeds the results back into the model.

Famous examples:
* **LangChain / LangGraph:** Industry standard for complex, stateful agent loops.
* **LlamaIndex:** Heavily optimised for retrieval (RAG) and data-aware agents.
* **AutoGen (Microsoft):** Popular for multi-agent conversations.
* **CrewAI:** Role-based abstraction built for teams of agents.

> **Key takeaway:** The harness does the actual *executing*, while the LLM does the *reasoning*.

### What is an AI Agent?

An **AI agent** is a **software system** that combines an **LLM**, a set of **tools**, and a **loop**, so the LLM can decide *what to do next* on its own, your code carries out those decisions, and the results are fed back in. This repeats until the task is finished or a limit is reached. Where a plain LLM only produces text, an agent can **act** (e.g., a coding agent that edits your repository; a support agent that looks up an order and issues a refund).

Three required parts:

| Part | What it means |
| --- | --- |
| **1 · Reasoning** | The LLM is the **decision-maker** (the policy): it selects the next action instead of filling a slot in a fixed sequence. |
| **2 · Tool use** | LLM can **request actions with effects outside** itself. Your code performs them. |
| **3 · Autonomy loop** | It can **repeat the cycle without a human between** steps. |

### Workflow vs. Agent

A **workflow** is a **fixed sequence** of steps where the order was decided before the program ran. Calling a tool is not what makes something an agent — **the loop is**.

Anthropic's wording: *"Workflows are systems where LLMs and tools are orchestrated through **predefined code paths**."*

| | Workflow | Agent |
| --- | --- | --- |
| **What decides the next step** | The programmer, in advance | The model, at runtime |
| **Shape of the code** | A fixed pipeline | A loop with a conditional exit |
| **Can it call tools?** | Yes | Yes |
| **Typical example** | Scrape Article → LLM Summarises → LLM Translates → Send Email | "Find the order, check the policy, issue the refund" |

### The Perceive–Reason–Act–Observe Cycle

1. **PERCEIVE** (assemble context: prompt + history + schemas) →
2. **REASON** (one model call) →
   * If **no tool calls** → **FINAL ANSWER** (the loop ends) → **END**
   * If **tool-call request** → **ACT** (your code runs the tool) → **OBSERVE** (result joins the history, appended as observation) → back to **PERCEIVE**.

**Critical:** The model never executes anything. It writes a request; your code parses it, runs it, and catches its errors.

#### When to Build Which?

* **Script or workflow when…**
  * You can write the steps down in advance
  * The input format is stable and the task repeats at volume
  * A wrong answer is worse than no answer (marksheets, invoices, anything regulated)
  * You need determinism, cheapness, or a clean audit trail
* **Agent when…**
  * You **cannot enumerate the steps** — the path depends on what you find
  * The input space is too varied to write branches for
  * The task is exploratory ("figure out why this test fails")
  * The number of steps is genuinely unknown ahead of time

> *"Find the simplest solution possible, and only increase complexity when needed."* … which *"might mean not building agentic systems at all."* — Anthropic, LangChain

### What Autonomy Costs & Hybrid Approach

* **One scripted call** = one model invocation.
* **An agent that loops ten times** = ten invocations:
  * **10× the tokens** (on a free tier, that is your real budget)
  * **10× the latency** (the user waits through all of them)
  * **10 independent chances to go sideways**, each needing its own error handling
* **Agents buy flexibility with predictability, latency, and tokens.** Buy it only when you need it.
* **Hybrid approach:**
  * **LangChain:** *"most agentic systems in production are a combination of workflows and agents"*
  * **LangGraph's** stated core strength: *"the ability to mix deterministic steps with LLM-driven agentic steps in a single graph"*

### Classical AI vs. Modern Agents

*"An agent is anything that can be viewed as perceiving its environment through sensors and acting upon that environment through actuators."* — Russell & Norvig (*Artificial Intelligence: A Modern Approach*)

* **Classical Agents** (e.g., thermostat, basic cleaning robot) are usually **rule-based** (`if temp < 20:` → turn on heater).
* **Modern AI Agents** (LLM-based) replace hardcoded rules with **semantic reasoning**, handling messy, unpredictable text and instructions that simple `if/else` logic could never capture.

### The Context Window & Design Levers

The **context window** is the **maximum number of tokens a model can process in a single request, counting input and output together**. Exceed it and you get an **API error**.

Claimants on the context window: System prompt, Tool schemas, Conversation history, Tool results, The model's output, Thinking tokens. In an agent, the window refills every iteration.

| Lever | What it does |
| --- | --- |
| **Truncate tool output** | Cap observation size at the source |
| **Focused tool schemas** | Fewer registered tools = smaller permanent tax |
| **Trim / summarise history** | Compress old turns; makes failover survivable |
| **Structured state** | Carry a compact `TypedDict` of facts instead of the raw transcript |
| **Selective retrieval** | The 4 relevant chunks, not the corpus |
| **Sub-agents** | Give a sub-task its own context; return only a summary |
| **Model tiering** | Cheap model summarises and routes; draws a **separate rate-limit bucket** |

### "The Prompt" & Structured Output

A **prompt** is the **complete set of text you send in one request**:

| Component | Role |
| --- | --- |
| **System prompt** | Identity, scope, persistent rules. Sent on **every** call, sits at **position 0**, never changes between iterations. |
| **Instructions / User Prompt** | Task-level directives: *how to approach this job.* Shorter-lived, more specific. |
| **Context** | Everything the model can see that **isn't** a directive: history, schemas, tool results, retrieved docs. |

*Context is informational. Instructions are imperative.*

**Structured output** is a response that **conforms to a schema you defined in advance** (**JSON Schema** is the interchange format; **Pydantic** and **TypedDict** are the Python ways to write one):

| | Prompt-based ("please reply in JSON") | Schema-constrained |
| --- | --- | --- |
| **What guarantees it** | Hope, and the model's goodwill | The sampler itself |

### Building the Agent Loop from Scratch

An **agent framework** implements the loop plus plumbing (state management, tool registration, checkpointing, streaming, tracing, retries).

```python
from google import genai
from google.genai.types import GenerateContentConfig, Tool, Content, Part, FunctionResponse
import requests

API_KEY = "xyz"
MODEL = "gemini-3.5-flash-lite"
MAX_STEPS = 5
SYSTEM_PROMPT = """You are a helpful assistant.
* Never guess a live value. Call a tool for it.
* If a tool fails, say so. Do not invent a result.
"""

get_weather = {
    "name": "get_weather",
    "description": "Get the current weather for a given location.",
    "parameters": {
        "type": "object",
        "properties": {"city": {"type": "string"}},
    },
}

def get_weather_tool(city):
    """Get the current weather for a given city using wttr.in API."""
    response = requests.get(f"https://wttr.in/{city}?format=3")
    if response.status_code == 200:
        return response.text
    return f"Failed to get weather for {city}. Status code: {response.status_code}"

CONFIG = GenerateContentConfig(
    tools=[Tool(function_declarations=[get_weather])],
    system_instruction=SYSTEM_PROMPT,
)

def run_task(question: str):
    client = genai.Client(api_key=API_KEY)
    history = [Content(role="user", parts=[Part(text=question)])]
    for step in range(1, MAX_STEPS + 1):
        print(f"\n--- Step {step} ---")
        # PERCEIVE
        resp = client.models.generate_content(
            model=MODEL, contents=history, config=CONFIG
        )
        # REASON: if no tool calls, we are done!
        if not resp.function_calls:
            return resp.text
        # The model's proposal goes into history
        history.append(resp.candidates[0].content)
        # ACT
        for fc in resp.function_calls:
            print(f"Calling tool: {fc.name} with args {fc.args}")
            if fc.name == "get_weather":
                result = get_weather_tool(**fc.args)
            # OBSERVE (send result back)
            history.append(Content(role="user", parts=[Part(
                function_response=FunctionResponse(
                    name=fc.name, response={"result": result}, id=fc.id
                )
            )]))
    return f"Stopped: hit MAX_STEPS of {MAX_STEPS}"
```

What this proved:
* Model proposed, your code **executed** → core definition of an agent
* A real API was called dynamically → tools in action
* `MAX_STEPS` guarantees it ends → termination guards
* System prompt guided behavior → agent constitution

---

## Lab 2 — Messages, `BaseChatModel`, `init_chat_model` & `create_agent`

*Source: `lab2-slides.pdf` (Artificial Intelligence - PUCIT)*

### The Four Things Written by Hand in Lab 1

| What you wrote | What it was for |
| --- | --- |
| `history = [...]` and re-sending it every call | The model is **stateless**. Memory was your job. |
| `for step in range(1, MAX_STEPS + 1)` | The **loop**. This is what made it an agent and not a chain. |
| `if fc.name == "get_weather": ...` | **Tool routing** — matching a requested name to real Python. |
| `MAX_STEPS` | A **termination guard**. Without it, a confused model loops forever. |

*"Chat" is a fiction maintained entirely by the client.* Every turn is a fresh, stateless call re-presenting the entire past as input.

### Why Roles and Authority Matter

If conversation history is just a list of strings, it becomes an undifferentiated soup of text (e.g., the 2023 Chevrolet dealership chatbot that agreed to sell a 2024 Tahoe for $1.00).

With **typed messages** (`from langchain.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage`):

| Type | Is | Carries |
| --- | --- | --- |
| `SystemMessage` | Persistent instructions (immovable rules) | The system prompt |
| `HumanMessage` | A user turn (untrusted turn) | User text |
| `AIMessage` | Model output | Text **and** `.tool_calls` |
| `ToolMessage` | Result of an execution (verified data from Python) | Result **and** `tool_call_id` |

### Provider Shapes & `BaseChatModel`

Every provider formats tool calls differently (OpenAI uses `choices[0].message.tool_calls[0].function.arguments` as a JSON string; Anthropic uses typed blocks inside `content[]`; Gemini uses `candidates[0].content.parts[0].function_call` with role `"model"`).

**`BaseChatModel` — the translator:**
* Standardises how you **use** a model (`SystemMessage`/`HumanMessage` → Integration Layer like `ChatGoogleGenerativeAI` or `ChatGroq` → HTTP → `AIMessage` with `.content` and `.tool_calls`).
* A chat model is a **translator and a transport**. Swapping `ChatGoogleGenerativeAI` for `ChatGroq` leaves the pipeline identical.

### `init_chat_model`

`BaseChatModel` standardises how you *use* a model, not how you *create* one. Instead of `if/elif` branches per provider:

```python
from langchain.chat_models import init_chat_model

GEMINI_MODEL = "google_genai:gemini-3.5-flash"
GROQ_MODEL = "groq:openai/gpt-oss-20b"

gemini = init_chat_model(GEMINI_MODEL, api_key="your_gemini_api_key")
groq = init_chat_model(GROQ_MODEL, api_key="your_groq_api_key")
llm = groq
```

### Plain Functions as Tools

```python
def get_weather(city: str) -> str:
    """Get the current weather for a given city."""
    return requests.get(f"https://wttr.in/{city}?format=3").text
```

* Function **name** → tool name
* **Docstring** → description the model uses to decide *when* to call
* **Type hints** → JSON schema (**not optional** — they *are* the schema)
* No default on `city` → `city` is **required**

### `create_agent`

Signature: `create_agent(model, tools=None, system_prompt=None)` (`debug=True` prints every step).  
*(Note: `create_react_agent`, `AgentExecutor`, `initialize_agent`, and `prompt="..."` are deprecated/removed in v1; use `from langchain.agents import create_agent` with `system_prompt`.)*

```python
from langchain.agents import create_agent
from llm import llm
import requests

def get_weather(city: str) -> str:
    """Get the current weather for a given city."""
    return requests.get(f"https://wttr.in/{city}?format=3").text

agent = create_agent(
    model=llm,
    tools=[get_weather],
    system_prompt="You are a helpful assistant.",
)

result = agent.invoke({
    "messages": [{"role": "user", "content": "What's the weather in Karachi?"}]
})
for m in result["messages"]:
    m.pretty_print()
```

* `{"messages": [...]}` **is the agent's state**.
* `result["messages"]` returns the full conversation; `result["messages"][-1]` is the final `AIMessage`.
* Final message properties:

| Use | When |
| --- | --- |
| **`.text`** | You want the answer (always a string) |
| **`.content_blocks`** | You need structure: text, reasoning, images, citations |
| **`.content`** | Debugging what the provider actually sent (`str` or `list[dict]`) |

---

## Lab 3 — Models, LangGraph `StateGraph`, State, Reducers & Conditional Workflows

*Source: `lab3-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### Assignment 1 Lessons & Model Capability

* `llm.py` uses `load_dotenv()` so API keys stay in `.env` and never appear in code.
* Example CGPA tools: `marks_to_grade_points`, `calculate_semester_gpa`, `calculate_new_cgpa`, `calculate_gpa_for_target`, `get_semester_courses`, `get_total_credit_hours`, `save_report`.
* **System prompt sections** prevent specific failures: no arithmetic (avoids mental math errors), never guess, ask clarifying questions gradually, what counts toward GPA, common request tool chains, impossible GPA > 4.0 handling, saving reports only when asked, output formatting.
* **The model is part of your system:** With `gpt-oss-20b`, the model skipped a gradual window-widening loop in the system prompt; with `gpt-oss-120b`, it followed the loop properly. **Your harness is not always the bottleneck; the model can be.**

### LangGraph Underneath `create_agent`

`type(agent)` is `<class 'langgraph.graph.state.CompiledStateGraph'>`.  
Visualize any graph with: `print(agent.get_graph().draw_mermaid())`.

| Graphs you've drawn | A LangGraph graph |
| --- | --- |
| A node holds data or a label | A **node** is a **function that runs** |
| An edge is a relationship | An edge means **what runs next** |
| You traverse it with an algorithm | `invoke()` **is** the traversal, starting at `__start__` |
| The path is fixed | The path depends on the data being carried |
| Nothing travels along edges | **State** travels with the traversal |

### State, Nodes, Edges & Reducers

```python
from typing import TypedDict
from langgraph.graph import StateGraph, START, END

class GradeState(TypedDict):
    marks: list[int]
    credit_hours: list[float]
    grade_points: list[float]
    gpa: float

def convert(state: GradeState) -> dict:
    """A node that converts marks to relative grade points."""
    grade_points = [marks_to_grade_points(i) for i in state["marks"]]
    return {"grade_points": grade_points}

def average(state: GradeState) -> dict:
    """A node that converts grade points to GPA."""
    gpa = calculate_semester_gpa(state["grade_points"], state["credit_hours"])
    return {"gpa": gpa}

builder = StateGraph(GradeState)
builder.add_node("convert", convert)
builder.add_node("average", average)
builder.add_edge(START, "convert")
builder.add_edge("convert", "average")
builder.add_edge("average", END)
graph = builder.compile()
```

* **Node** = `function(state) -> dict` of changes (return **only** the keys you changed).
* **Reducers:** Without a reducer, the last write wins. With `Annotated[list[str], operator.add]`, old and new values are merged (`old + update`).

### Conditional & Iterative Workflows

```python
def router(state: MyState) -> str:
    if state["gpa"] < 2.0:
        return "talk_to_advisor"
    else:
        return "continue_study"

builder.add_conditional_edges("average", router, ["talk_to_advisor", "continue_study"])
```

* **Solid edges:** always taken. **Dotted edges:** decided at runtime by `router`.
* **Iterative workflows** point an edge back to repeat a controlled cycle until the goal is met.
* **Recursion limit:** `app.invoke(inputs, config={"recursion_limit": 6})` (`create_agent` defaults to `9999`; LangGraph defaults to `10,007`).

#### Prompt Loop vs. Graph Loop

| | Prompt (Assignment 1) | Graph |
| --- | --- | --- |
| Where the loop lives | English, in system prompt | Python: `route` and arrow back |
| Where it goes next | Wherever the model decides | A line of code |
| Model calls | Many | **0** |
| Same answer every run? | No | **Yes** |
| Handles any question? | **Yes** | **No**, only this one |

### Deconstructing `create_agent` in LangGraph

| `create_agent` did | LangGraph equivalent |
| --- | --- |
| Chose the state | `StateGraph(MessagesState)` |
| Put system prompt in front of every call | `[SystemMessage(system_prompt)] + state["messages"]` |
| Ran the tools, answered each call | `run_tools` — one `ToolMessage` per `tool_call_id` |
| Decided: tools, or done | `route` + `add_conditional_edges` |
| Wired and compiled it | Three edges + `compile()` |

**Guideline:** Default to `create_agent`. Drop to `StateGraph` when the flow isn't one `model ⇄ tools` loop (fixed steps, code decisions, multiple distinct LLM roles, parallel work). Real systems often combine both.

---

## Lab 4 — `@tool`, `bind_tools`, `ToolNode`, Failure Modes & Structured Output

*Source: `lab4-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### `@tool` and `StructuredTool`

* `@tool` turns a Python function into a `StructuredTool` (subclass of `BaseTool`), generating `.tool_call_schema.model_json_schema()`.
* `@tool(parse_docstring=True)` parses Google-style docstrings so `Args:` descriptions map directly to parameter schema descriptions instead of dumping the whole docstring into the tool description.

#### What the Model Sees vs. Never Sees

| The model sees | The model never sees |
| --- | --- |
| The name | The function body |
| The description | Variable names inside it |
| Argument names, types, limits | Your comments |

**Writing good tool descriptions:**
1. Say **when** to use it, not only what it does.
2. If another tool is close, say when **not** to use this one.
3. Name arguments the way a person would ask (`city`, not `c`).

### `bind_tools`, `ToolNode`, and `tools_condition`

Writing about tools in the system prompt is **not** giving tools to the model. Use `llm.bind_tools(tools)` (returns a new model object; binding runs nothing).

```python
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.graph import StateGraph, MessagesState, START

llm_with_tools = llm.bind_tools(tools)

def model(state: MessagesState) -> dict:
    reply = llm_with_tools.invoke([SystemMessage(system_prompt)] + state["messages"])
    return {"messages": [reply]}

builder = StateGraph(MessagesState)
builder.add_node("model", model)
builder.add_node("tools", ToolNode(tools))
builder.add_edge(START, "model")
builder.add_conditional_edges("model", tools_condition)
builder.add_edge("tools", "model")
app = builder.compile()
```

*(Never use `ToolExecutor` from old tutorials—it no longer exists.)*

### Three Ways a Tool Can Fail

1. **An error message the model can read:** It explains, or tries again with better arguments.
2. **A crash:** Loud. You see the traceback and fix it.
3. **A silent wrong answer:** Nothing tells you, and the user trusts it (the worst failure mode).

### Structured Output

When your code needs data rather than prose (e.g., `CourseResult(course='Artificial Intelligence', marks=78, passed=True)`), use **structured output**—a schema the model **must** fill in.

---

## Lab 6 — Short-Term Memory (Checkpointers) & Streaming

*Source: `lab6-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### Threads & Checkpointers (Short-Term Memory)

* **Thread:** One chat/conversation, identified by a `thread_id` (like separate WhatsApp chats).
* **Checkpointer:** Saves the chat state after every step the agent takes.
* With a checkpointer, you send **only the new message + `thread_id`** in `config`:

```python
from langgraph.checkpoint.memory import InMemorySaver

memory = InMemorySaver()
agent = create_agent(llm, tools=tools, system_prompt=SYSTEM_PROMPT, checkpointer=memory)
config = {"configurable": {"thread_id": "talha"}}

agent.invoke({"messages": [HumanMessage("I am talha")]}, config)
agent.invoke({"messages": [HumanMessage("What is my name?")]}, config)
```

* Inspect snapshots: `agent.get_state(config)` (latest) and `agent.get_state_history(config)` (all snapshots, newest first). One checkpoint per **step**, so crashed runs can resume.

#### Checkpointer Backends

| Checkpointer | Lives in | Package |
| --- | --- | --- |
| `InMemorySaver` | RAM (dev only; lost on exit) | Comes with `langgraph` |
| `SqliteSaver` | A `.db` file | `langgraph-checkpoint-sqlite` |
| `PostgresSaver` | A database server (production) | `langgraph-checkpoint-postgres` |

```python
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver

memory = SqliteSaver(sqlite3.connect("chats.db", check_same_thread=False))
```

* `memory.list(None)` lists every saved checkpoint; `memory.delete_thread("talha")` deletes a thread.

### Streaming

Use `agent.stream(..., stream_mode=..., version="v2")` so users don't stare at a blank screen:

| `stream_mode` | A chunk arrives… | `chunk["data"]` |
| --- | --- | --- |
| `"updates"` | When a node finishes | `{"model": {"messages": [AIMessage]}}` or `{"tools": {...}}` |
| `"messages"` | Every few tokens the model writes | `(token, metadata)` |
| `"values"` | After each step, the **whole** state | `{"messages": [...all...]}` |

You can pass a list: `stream_mode=["updates", "messages"]` and check `chunk["type"]`.

#### Streaming Examples

```python
# Watching steps ("updates")
for chunk in agent.stream(inputs, config, stream_mode="updates", version="v2"):
    for node, update in chunk["data"].items():
        msg = update["messages"][-1]
        if node == "model" and msg.tool_calls:
            for call in msg.tool_calls:
                print(f"[model asks for] {call['name']}({call['args']})")
        elif node == "tools":
            print(f"[tool {msg.name} returned] {msg.content}")
        else:
            print("Agent:", msg.text)

# Typing effect ("messages")
for chunk in agent.stream(inputs, config, stream_mode="messages", version="v2"):
    token, metadata = chunk["data"]
    if metadata["langgraph_node"] == "model" and token.text:
        print(token.text, end="", flush=True)
```

---

## Lab 7 — Model Context Protocol (MCP) & `MCPAdapter`

*Source: `lab7-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### Why MCP?

Previously, tools were written in Python inside the same project in LangChain's format. **MCP (Model Context Protocol)**, introduced by Anthropic (Nov 2024), is an open standard (JSON-RPC protocol) for how an AI app **discovers** and **calls** tools living in another program—turning $N \times M$ custom integrations into $N + M$.

### Architecture & Transports

* **Host:** The app the user talks to (your Python program with LLM + `create_agent`).
* **Client:** The connector inside the host, one per server.
* **Server:** A program offering tools, resources, or prompts (never sees the LLM; only answers the client).

| Transport | How it works | Examples |
| --- | --- | --- |
| **stdio** (local) | Host starts server as a child process; talks over `stdin`/`stdout` | Filesystem server, local Python tools |
| **Streamable HTTP** (remote) | Server runs at a URL; host sends HTTP `POST` requests | DeepWiki, LangChain docs, GitHub |

*(Opening an MCP URL in a browser returns `405 Method Not Allowed` because browsers send `GET` and MCP accepts `POST`.)*

**Server Primitives:**
* **Tools** (called by the model)
* **Resources** (read by the app as context)
* **Prompts** (templates picked by the user)

#### Building an MCP Server (`fastmcp`)

```python
from fastmcp import FastMCP

mcp = FastMCP("cgpa")

@mcp.tool
def marks_to_grade_points(marks: int) -> float:
    """Converts an exam mark (0-100) to a grade point on the 4.0 scale."""
    ...

if __name__ == "__main__":
    mcp.run()  # stdio
```

### Using MCP Servers with `MCPAdapter` (Async)

`from langchain.mcp import MCPAdapter` (LangChain 1.4, beta): connects to servers, discovers `tools/list`, and translates MCP tools into LangChain `StructuredTool`s.

| You pass to `MCPAdapter` | Meaning | Transport |
| --- | --- | --- |
| `"https://mcp.deepwiki.com/mcp"` | Server running at a URL | Streamable HTTP |
| `Path("server.py")` | Local Python file (child process) | stdio |
| `{"mcpServers": {...}}` | Multiple servers (tools get server-name prefix) | Per entry |
| `Client(url, auth="key")` (from `fastmcp`) | Server requiring key/login | HTTP |

```python
import asyncio
from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from llm import llm

CONFIG = {
    "mcpServers": {
        "wiki": {"url": "https://mcp.deepwiki.com/mcp"},
        "docs": {"url": "https://docs.langchain.com/mcp"},
        "time": {"command": "uvx", "args": ["mcp-server-time"]},
    }
}

async def main():
    async with MCPAdapter(CONFIG) as adapter:
        tools = await adapter.list_tools()
        agent = create_agent(llm, tools=tools)
        result = await agent.ainvoke({
            "messages": [{"role": "user", "content": "What is langgraph about?"}]
        })
        print(result["messages"][-1].text)

asyncio.run(main())
```

**Common mistakes:**
1. Calling `agent.invoke(...)` instead of `await agent.ainvoke(...)` (MCP tools are async-only).
2. Passing `"server.py"` as a `str` instead of `Path("server.py")`, or running the agent outside the `async with` block.

---

## Lab 8 — Middleware, Observability (LangSmith), HITL & Long-Term Memory (Store)

*Source: `lab8-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### Context Overflow & Middleware

When chats run for 40+ turns, hitting the context window fails the call (automatic retries don't fix overflow), slows calls down, increases cost, and degrades accuracy.

**Middleware** (`langchain.agents.middleware`) is a stackable add-on passed via `middleware=[...]` to `create_agent` that runs automatically at hooks like `before_model`, `after_model`, or around tool calls without rewriting the loop.

| Middleware | What it does |
| --- | --- |
| `SummarizationMiddleware(model=llm, trigger=("tokens", 500), keep=("messages", 2))` | Sits in front of `model`; summarizes old messages when tokens exceed trigger |
| `ToolErrorMiddleware(on_error=on_error)` | Catches tool exceptions and returns a `ToolMessage` so the model can recover |
| `ModelFallbackMiddleware("groq:openai/gpt-oss-20b")` | Falls back to backup models if the primary provider fails or rate-limits |
| `ModelRetryMiddleware` / `ToolRetryMiddleware` | Retries with backoff before giving up |
| `HumanInTheLoopMiddleware(interrupt_on={...})` | Pauses before listed tools (`approve`, `edit`, `reject`, `respond`); **requires a checkpointer** |
| `LLMToolSelectorMiddleware(model=llm, max_tools=8, always_include=[...])` | Uses a selector model to pick relevant tools when tool count is huge |
| `TodoListMiddleware()` | Adds `write_todos` (`pending`, `in_progress`, `completed`) and `after_model` check |
| `ModelCallLimitMiddleware(run_limit=10)` | Stops after N model calls |
| `ToolCallLimitMiddleware(tool_name="search", run_limit=3)` | Caps calls to one tool or all tools |
| `PIIMiddleware("email", strategy="redact")` | Detects PII (`email`, `credit_card`, `ip`, `mac_address`, `url`, custom regex) and `redact`/`mask`/`hash`/`block`s |
| `ContextEditingMiddleware` | Clears old tool results when context gets big |

Custom middleware can be written with decorators like `@before_model(can_jump_to=["end"])` or `@dynamic_prompt`.

### Observability & LangSmith

Chat history alone misses failed calls, fallback events, middleware actions, latency, tokens, cost, and exact prompts.
* **Logs:** text records of events.
* **Metrics:** numbers over time (tokens, cost, latency, error rate).
* **Traces:** tree of every model call, tool call, and middleware step in one run.

Enable **LangSmith** with no code changes via `.env`:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_AGENT_ID=lab8-calculator
LANGSMITH_AGENT_ENVIRONMENT=local
```

### Long-Term Memory (LangGraph `Store`)

Checkpointers handle **short-term memory** (inside one `thread_id`). A **Store** handles **long-term memory** (facts about a user across all threads: Semantic facts, Episodic experiences, Procedural how-tos).

| | State | Context | Store |
| --- | --- | --- | --- |
| **What** | `messages`, `todos`, … | App-provided data (`user_id`, `role`) | Long-term memories |
| **Lives** | One thread (checkpointer) | One `invoke` call | Forever, across threads |
| **Model sees it?** | Yes | **No**, only your code | Only what you put in the prompt |
| **In a tool** | `runtime.state` | `runtime.context` | `runtime.store` |

* **Never** let the model pass `user_id` as a tool argument (security risk). Pass it via `ToolRuntime[Context]`.
* Store operations: `put(ns, key, value)`, `get(ns, key)`, `search(ns_prefix)`, `search(ns, query=...)`, `delete(ns, key)`.
* Use `@dynamic_prompt` to auto-inject relevant memories before every model call (and configure semantic search on the store with embeddings like `ollama:nomic-embed-text` when memories grow).
* Store backends: `InMemoryStore` (demos/tests), `SqliteStore` / `AsyncSqliteStore` (local apps), `PostgresStore` (production).

### Introduction to RAG

Plain LLMs suffer from **outdated knowledge**, lack of **private data**, and **hallucinations**. **RAG (Retrieval-Augmented Generation)** automates in-context learning in two halves:
1. **Indexing (once):** Load (`PdfReader`) → Split (`RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)`) → Embed (`init_embeddings("ollama:nomic-embed-text")`) → Store (`InMemoryVectorStore`).
2. **Query (every question):** Embed question → Retrieve top-k chunks (`as_retriever(k=4)`) → Augment prompt (`"Answer using ONLY this context..."`) → Generate.
3. **Agentic RAG:** Wrap retrieval as a `@tool` (`rag_tool`) so the agent decides *when* to search and can re-query.

---

## Lab 9 — RAG, CRAG, Self-RAG, Agentic RAG & Deep Agents

*Source: `lab9-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### Document Loaders (2026)

`langchain-community` was sunset and archived in June 2026. Recommended options:

| Option | How | Good for | Trade-off |
| --- | --- | --- | --- |
| **Custom** | `pypdf`, `python-docx`, `open()` → `Document` | 2–3 formats, full control | You maintain it |
| **Docling** | `langchain-docling`: `DoclingLoader` | PDFs with tables/layout, Word, slides, images (local/free) | Heavy install, slow on CPU |
| **Unstructured** | `langchain-unstructured`: `UnstructuredLoader` | Widest set of file types | Hosted API sends files out |
| **Hosted file search** | Gemini File Search, OpenAI, Bedrock KB | Zero pipeline; built-in citations | Files leave machine; provider lock-in |

Vector stores (`InMemoryVectorStore`, `Chroma`, `FAISS`, `pgvector`, `Pinecone`, `Qdrant`) share the same interface: `add_documents`, `similarity_search`, `as_retriever`.

### Naive RAG Problems & Advanced RAG Patterns

Naive (2-step) RAG always trusts retrieved chunks, fails on vague queries, and has no fallback when documents lack the answer.

* **CRAG (Corrective RAG):** A `Retrieval Evaluator` grades chunks (`yes` / `partly` / `no`).
  * `Correct` → answer from retrieved docs.
  * `Incorrect` → drop chunks, rewrite query, fall back to web search (e.g., Tavily).
  * `Ambiguous` → keep `partly` docs + add web search.
* **Self-RAG:** The model checks itself at four points:
  1. *Retrieve?* (skip for `"hi!"`)
  2. *Relevant?* (drop bad chunks; rewrite if none left)
  3. *Grounded?* (regenerate if hallucinating)
  4. *Useful?* (rewrite and search again if half-answered)
* **CRAG / Self-RAG vs. Agentic RAG:** CRAG/Self-RAG are **graph-decided** (predictable, testable, bounded); Agentic RAG is **model-decided** (flexible, can search 0, 1, or 3 times).

### Capstone Requirements & Andrew Ng's 4 Patterns

**LangSmith evaluation is required in the capstone:** (1) a dataset of real questions (10+), (2) at least one LLM-as-judge evaluator (+ code evaluators), (3) before/after comparison experiments.

Andrew Ng's four agentic design patterns: **Tool use**, **Reflection**, **Planning**, **Multi-agent**.

### Deep Agents (`create_deep_agent`)

`create_deep_agent` packages the `create_agent` loop with pre-built subsystems for long, multi-step autonomous tasks:
* **Execution environment:** Tools, virtual filesystem, optional sandbox, REPL
* **Context management:** Skills (`SKILL.md` loaded on demand), memory (`AGENTS.md` loaded every run), summarization, context offloading, prompt caching
* **Delegation:** Subagent spawning (`subagents=[...]`) and optional planning (`TodoListMiddleware()`)
* **Steering:** HITL (`interrupt_on={...}` + checkpointer)

### Reasoning Models

Models like `groq:openai/gpt-oss-20b` (`reasoning_effort="high"`, `reasoning_format="parsed"`) produce `reasoning` blocks in `msg.content_blocks` before the final answer—improving planning and reducing mistakes at the cost of extra tokens and latency.

---

## Lab 10 — Deep Agents, Context Engineering, Multi-Agent Patterns, Guardrails & Evals

*Source: `lab10-slides-deck.pdf` (Artificial Intelligence - PUCIT)*

### Why Deep Agents?

METR (2025) measured that the length of tasks AI agents can complete has been **doubling roughly every 7 months**. On long tasks, plain `create_agent` loses the plan, fills its context, mixes roles in one prompt, and has no checkpoint before risky actions.

| Layer | Adds | Use when | Examples |
| --- | --- | --- | --- |
| **Runtime** | Durable execution, streaming, persistence, HITL | Low-level control, long stateful workflows | **LangGraph**, Temporal |
| **Framework** | Abstractions, integrations | Getting started, team standard | **LangChain (`create_agent`)**, OpenAI Agents SDK, Google ADK |
| **Harness** | Predefined tools, prompts, subagents | Autonomous agents, complex multi-step tasks | **Deep Agents**, Claude Agent SDK, Manus |

### Deep Agent Built-in Tools & Backends

Default tools: `ls`, `read_file`, `write_file`, `edit_file`, `delete` (`deepagents >= 0.7`), `glob`, `grep`, `task` (spawn subagent), and `execute` (sandbox backends only). `write_todos` requires `TodoListMiddleware()`.

**Backends:** `StateBackend` (default, ephemeral), `FilesystemBackend(root_dir=..., virtual_mode=True)` (disk), `StoreBackend` (cross-thread), `CompositeBackend` (route `/memories/` to store, rest to state).

### Code Execution & Browser Use

* **CodeAct / Code Execution:** Writing a script to loop over tools cuts turns and tokens, but running model-written code is dangerous (`rm -rf`, reading `.env`/secrets, data exfiltration, prompt injection).
  * **Code interpreter:** `CodeInterpreterMiddleware(ptc=[...])` (`langchain_quickjs`) — in-process JS sandbox with explicit tool permission list (`ptc`).
  * **Sandbox backend:** Daytona, Modal, E2B, Runloop, LangSmith Sandbox (`execute` tool isolated from host).
* **Browser Use:** `StagehandMiddleware` (`snapshot`, `run`, `screenshot`), Playwright MCP, or `agent-browser` for tasks without APIs or end-to-end UI testing. Highest risk—use test accounts, HITL before submitting/paying, remote browsers (Browserbase), and isolate in a subagent.

### Context Engineering

Fighting **context rot** and **context bloat** ("what should each model see, right now?"):
1. **Keep it out:**
   * **Offloading:** Tool results > 20k tokens → `/large_tool_results/<id>`; human messages > 50k tokens → `/conversation_history` (model sees preview).
   * **Skills:** Only `name + description` at startup; full `SKILL.md` loaded on demand.
   * **Memory (`AGENTS.md`):** Short curated rules, minimal.
   * **Subagents:** Messy intermediate work stays inside the subagent's context.
2. **Filter it:**
   * **Summarization:** Triggered at 85% context before model calls; originals saved to `/conversation_history`, recent ~10% kept verbatim; repeats as a loop.
   * **Context editing:** `ContextEditingMiddleware(edits=[ClearToolUsesEdit(trigger=100000, keep=3)])`.
   * **Offloading old writes:** Past 85%, old `write_file`/`edit_file` tool calls shrink to file pointers.
   * **Prompt caching:** Speeds up/cheaper unchanged prompt prefixes.

### Five Multi-Agent Patterns

| Pattern | How it works | Who controls flow |
| --- | --- | --- |
| **Subagents** | Main agent calls specialists as tools; only final notes return | Main agent |
| **Skills** | One agent loads specialized `SKILL.md` prompts on demand | One agent |
| **Handoffs** | A tool returns `Command(update={"active_agent": ...})` to switch the active agent | Whoever is active |
| **Router** | Classifier decomposes/routes query (one or many in parallel via `Send`), then synthesizes | The classifier |
| **Custom workflow** | Custom LangGraph graph mixing fixed steps and agents | Graph code |

### Guardrails & Agent Security

* **Deterministic guardrails:** Rules, regex, keyword lists (fast, cheap, predictable; miss nuance).
* **Model-based guardrails:** LLM/classifier judges (catches nuance; slower, costs tokens, can be wrong).
* **Layering:** Deterministic first (`PIIMiddleware`, `@before_agent`), model-based last (`@after_agent`), **HITL** before irreversible/outward-facing actions.
* **Prompt injection & The Lethal Trifecta (Simon Willison, 2025):** (1) Private data + (2) Untrusted content + (3) A way to send data out. Remove one leg or put a human in front of the third.
* **OWASP Top 10 for Agentic Applications (2026):** Least privilege, untrusted text is data (not instructions), HITL before irreversible actions, sandbox code, trace everything in LangSmith.

### Evals & Trajectory Evaluation

* **LangSmith Eval Pipeline:** Dataset → Target (`agent`) → Evaluators (code checks + LLM judges via `openevals`) → Experiment → Compare (`v1` vs `v2` on scores, cost, latency; pin judge and target models).
* **4 Standard RAG Evaluators:** Correctness, Relevance, Groundedness, Retrieval relevance.
* **Trajectory Evals (`agentevals`):** Check *how* the agent got the answer using `create_trajectory_match_evaluator` (`strict`, `unordered`, `subset`, `superset`) or `create_trajectory_llm_as_judge`.
* **Benchmarks vs. Your Own Evals:** Public benchmarks (SWE-bench, GAIA, $\tau$-bench, WebArena) measure general model strength; only your own eval tells you if *your* agent works for *your* users.

### Local Studio (`langgraph dev`)

Run `langgraph dev` with a `langgraph.json` pointing to an exposed `agent` (without calling `chat(agent)` on import or passing a custom checkpointer) to launch a local Agent Server at `localhost:2024` with LangSmith Studio visualization for graph, state, threads, and interrupts.
