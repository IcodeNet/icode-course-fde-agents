An agent on a laptop calls tools in its own program. At a customer, the tools are the customer's own systems: other teams own them, every call needs a sign-in, and a wrong change moves a real lorry to a real bay. This course teaches how to give agents access to those systems that is narrow, signed in and approved, in Python, for a synthetic freight company, with every test offline and at no cost.

**The goal.** Expose a customer's systems to AI agents the way production teams do: MCP servers with narrow, typed tools, callers signed in with only the scopes their job needs, every change approved by a named person, driven by LangGraph or the Claude Agent SDK, with sub-agents and agent skills. We build the [depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator) for an invented haulier, because "what can it touch, and who said yes?" is the first question every customer asks about an agent.

**The main terms.**

| Term | The question it answers |
|---|---|
| MCP server, tool and resource | How does an agent reach a customer's system, and what may it do or read there? |
| Transport | How do the agent and the server talk: in memory, as a child process, or over HTTP? |
| Access token and scope | Who is calling, and which rights does it have? |
| Least privilege | How little can each caller have and still do its job? |
| Human approval | Who agreed to this change, and when? |
| Claude Agent SDK | How do we run Claude Code's agent loop from our own program? |
| Sub-agent and agent skill | How does an agent hand one job to a helper, or load a procedure only when it needs it? |
| Recorded reply | How do we test all of it with no network, no key and no money? |

**Where this course fits.** It is course 3 of the forward deployed AI engineer track, after [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python) and [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models). On the track it comes straight after [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course), whose lessons 5 to 12 (agents, middleware, human approval, supervisors and MCP tools) it builds on and does not teach again. [RAG and semantic search](https://github.com/IcodeNet/icode-course-rag-search) comes next on the track, then [course 4, Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval).

**What is ready:** Module 0, the opening, an access map for the depot coordinator, and a review of the demo MCP server the customer already has; and Module 1, the dock schedule server: narrow tools, structured results and safe errors, resources and a prompt, a careful client of the dock system's API, and a contract check on its listing; and Module 2, the server on the customer's network: HTTP under its own name, signed-in callers only, a scope per tool and one depot per caller, and an audit line for every call; and Module 3, signing in to the customer's systems: the agent's own identity or a person's, tokens from the identity provider, a narrower token to act for a person, and an MCP client that checks each server before it signs in; and Module 4, human approval: proposals that a named supervisor decides, approvals bound to one exact change, asking the person through the protocol, and escalation when nobody answers; and Module 5, the Claude Agent SDK: Claude Code's loop from Python, the coordinator's tools and the dock server, its rules in a permission callback and hooks, and the same task in LangGraph; and Module 6, sub-agents and agent skills: a delay analyst with read-only tools and its own context, the depot's bay re-plan procedure as a skill, and tests that keep a skill working; and Module 7, the capstone, the acme-freight depot and fleet coordinator: the customer's brief as success criteria a test can count, the telematics and dock servers each with its own scope, one coordinator with its analyst, its skill and a deadline that escalates, and 30 recorded runs that meet the criteria, with a written handover. Its solution is the first version of [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator).

**Before you start:** you need LangChain and LangGraph and course 1, or the same skills, and Python 3.12 or later from [python.org](https://www.python.org/downloads/) (`python3 --version` checks it). `npm run setup` installs the MCP Python SDK and the course's tools into its own environment, and `npm run doctor` checks them. No API key is needed. Step 0.1, **Start here**, explains everything in full.

**Optional, free: a real model on your computer.** [Ollama](https://ollama.com/download) runs open models locally. No test needs it, and no step of Module 0 uses it. `npm run local-model` checks it, starts it, and downloads the course's model, llama3.2; if Ollama is missing, it says how to install it.

**Not sure what is set up?** Run `npm run help` in the `course` folder. It shows what is done, explains each step and gives the next command. It changes nothing.

**New to Icode Workshop?** Watch the [short video](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-90s.mp4) (1 minute 24 seconds).
