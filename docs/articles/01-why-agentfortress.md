# We Gave AI Agents the Keys. We Forgot to Build the Locks.

*Article 1 of a series on governing AI agents in the enterprise.*

A year ago, most organisations were asking whether their AI could *answer* a question well. Today they're deploying AI that *acts* — agents that query databases, call internal APIs, run code, file tickets, move money, send emails, and increasingly, hand work off to other agents.

That shift from *answering* to *acting* is the most important thing to happen in enterprise technology this decade. It is also the most quietly dangerous. Because somewhere in the rush to ship, a question got skipped:

**Who is actually in control of what these agents can do?**

## The gap nobody owns

For decades we've been disciplined about two kinds of actors inside our systems.

**Humans** we govern with identity, least-privilege access, segregation of duties, approvals, and audit trails. When a person does something consequential, there's a record, a role, and accountability.

**Software** we govern with change management, code review, testing, and release controls. Deterministic code does the same thing every time, so we can reason about it, test it, and sign off on it.

AI agents fall into the gap between the two — and inherit the safeguards of neither.

An agent is not deterministic software: it's probabilistic, it improvises, and the same input can produce different actions on different days. But it isn't an accountable human either: it doesn't own its decisions, it can be talked into things, and it operates at machine speed and scale. It is a *non-deterministic actor holding real permissions* — and most organisations are governing it with a paragraph of polite instructions in a prompt.

We've handed out the keys. We just never built the locks.

## "Shadow AI" is already here — and it has hands

Think about how agents actually enter a company today. A team picks a framework. Someone wires in a few tools and some credentials. It works in a demo, so it ships. Another team does the same with a different framework. A vendor ships you one. An employee builds one over a weekend.

Now multiply that across the organisation and ask the questions a security or risk leader is paid to ask:

- Which agents are running right now, and what can each one actually *do*?
- What data can they reach? What systems can they touch? Can they reach the open internet?
- Which agents can invoke *other* agents — and does anyone cap how deep that chain goes?
- When an agent did something last Tuesday, can you reconstruct *why* — the full decision trail — six months later for an auditor?
- If one agent is compromised or simply goes off the rails, what stops the blast radius from spreading?

For most organisations, the honest answer to nearly all of these is: *we don't know.* This is "shadow IT" all over again — except this time the shadow has hands. It doesn't just hold sensitive data; it takes actions with it.

## Why "just tell the agent not to" doesn't work

The instinct is to fix this in the prompt: *"You are a careful assistant. Never access customer PII. Always stay in scope. Do not run destructive commands."*

This feels like a control. It isn't. It's a **request**.

A prompt instruction is a *soft* constraint — a suggestion the model is free to ignore, forget under a long context, or be argued out of. And agents are routinely argued out of things, because they consume untrusted content: a web page, an email, a document, a tool's response. Hidden inside that content can be instructions the agent dutifully follows — the attack pattern known as prompt injection. Security researchers have a name for the most dangerous recipe: the **"lethal trifecta"** — an agent with access to private data, exposure to untrusted content, *and* a way to communicate externally. Any agent with all three can be turned into an exfiltration tool by text it reads, not by code you wrote.

You cannot close that gap by asking the agent more nicely. The lesson the security profession learned long ago applies here without exception:

> **A control that can be talked out of is not a control.**

If an agent *must not* be able to do something, the answer is not to tell it not to. The answer is to make sure it is never *given* the ability in the first place — and to enforce that in code that the agent cannot reason its way around.

## Governing agents the way we already know how to govern

Here's the reframe this series is built on, and it's not exotic. It's the application of principles security teams have trusted for decades — to a new kind of actor.

**Treat the runtime as the security boundary, not the agent.** Don't try to make a clever agent into a safe one. Put *every* agent inside an environment that enforces the rules from the outside — the way an operating system enforces permissions on a process regardless of what that process intends.

From that single move, the controls we already believe in fall naturally into place:

- **Least agency.** Every agent gets the *minimum* tools, data, autonomy, and peers its job requires — and nothing more. Default deny, not default allow.
- **Hard constraints over soft ones.** Critical limits live in code — the walls — not in a prompt that can be overridden. An agent isn't *asked* to stay in scope; stepping out simply isn't an available action.
- **Fail closed.** When a decision is ambiguous or something errors, the safe answer is *no*. Deny beats allow, every time.
- **Total auditability.** Every model call, every tool use, every agent-to-agent message, every allow/deny decision is written to an append-only ledger. Not for punishment — for the thing governance has always needed: the ability to answer *what happened, and why*.
- **Human approval where it counts.** Some actions shouldn't happen on an agent's say-so. The consequential ones pause for a person.

None of this is about distrusting AI. It's about giving AI a place it can operate *safely* — so the organisation can say yes to agents with confidence, instead of saying yes with its fingers crossed.

## What I'm building — and why I'm writing about it

Over the past months I've been building exactly this: a self-hosted harness that treats itself as a fortress, with AI agents as residents living inside walls they cannot climb. The agents do the thinking; the surrounding system does the enforcing. Crucially, it's **generic** — the fortress never needs to know what an agent *does* to govern how it behaves, and it can take an agent someone else built, in any framework, and govern it **from the outside without modifying a single line of its source.**

I'm not going to unpack the whole architecture today. This series will go feature by feature — the guardrail engine, the prompt firewall, the output controls, auditability, inter-agent trust, and the onboarding engine that lets you import *any* agent and wrap governance around it. Each piece addresses a specific, concrete fear on the list above, and I want to give each one the space to be understood on its own.

For now, I'll leave you with the question I'd encourage every leader deploying agents to sit with this week:

**If one of your AI agents did something it shouldn't have tomorrow — could you prove it was impossible, or would you be hoping it just wouldn't?**

The difference between those two answers is the difference between governance and luck.

The project is called **AgentFortress**, and it's heading to GitHub. In the next article, I'll go inside the walls — and show what it actually means to enforce a rule an agent *cannot* argue its way around.

*Follow along if you're wrestling with the same questions. I'd genuinely like to hear how your organisation is thinking about agent oversight — the comments are open.*
