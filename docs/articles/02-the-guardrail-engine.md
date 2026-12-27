# The Wall That Can't Be Talked Down: Inside AgentFortress's Guardrail Engine

*Article 2 of a series on governing AI agents in the enterprise.*

In the [first article](01-why-agentfortress.md) I argued that a control an agent can be talked out of isn't a control — it's a request. I ended on a promise: to go inside the walls and show what it actually means to enforce a rule an agent *cannot* argue its way around.

This is that article. It's a little more technical than the last — deliberately. Because "we enforce it in code, not in the prompt" is easy to say and hard to do well, and the difference lives in the details.

Meet the component at the centre of gravity: **the guardrail engine.**

![The guardrail engine: one enforcement point judges every action an agent attempts, in code, before it runs.](assets/02-guardrail-engine.png)

## One idea: every action is judged before it happens

Here's the mental shift. Most "AI safety" lives *inside* the model — a better system prompt, a fine-tune, a refusal. That's the agent policing itself, and a self-policing actor is exactly what we can't rely on.

AgentFortress moves the decision *out* of the agent and into the surrounding runtime. The agent doesn't decide what it's allowed to do. The engine does — and it decides *before* anything runs.

Concretely, everything an agent tries to do is modelled as an **Action**, and there are only a handful of kinds:

- `tool_call` — call a tool (query a database, hit an API)
- `sandbox_command` — run a shell command
- `memory_write` — persist something into long-term memory
- `delegation` — hand work to another agent
- `input` — bring untrusted content into context

Every one of these passes through a single chokepoint — the **gate** — on its way to execution. In the agent loop, a tool call is handed to the gate first; only if the gate returns *allow* does the tool actually run. A denied action never executes. It isn't "executed and then flagged." It simply doesn't happen.

That's the whole philosophy in one sentence: **enforcement comes before execution, not after.**

## How a decision is actually made

When an action reaches the engine, it's evaluated against that agent's **guardrail profile** — a declarative policy (which tools are allowed, which are denied, resource budgets, autonomy limits, output rules). The engine then asks a set of independent **checks** to weigh in.

Each check owns exactly one OWASP control family, mapped to the OWASP Top 10 for Agentic Applications:

| Check | Guards against (OWASP) |
|---|---|
| Tools | ASI02 — tool misuse / excessive agency |
| Resources | LLM10 — unbounded consumption (token/step/cost caps) |
| Input | ASI01 — goal hijack / prompt injection |
| Execution | ASI05 — unexpected code execution |
| Autonomy | ASI09/ASI10 — human-trust exploitation, rogue agents |
| Memory | ASI06 — memory / context poisoning |
| Collaboration | ASI07 — insecure inter-agent comms |

The design detail that makes this scale is **abstention**. A check that doesn't recognise an action returns `None` — it stays silent. The memory check has no opinion about a shell command; the tools check has nothing to say about a delegation. Each check only speaks on the actions it actually owns.

This is why adding a new control is a one-file change. You write a check that abstains on everything except the action kind it cares about, add it to the list, and *nothing else in the system has to change*. The engine was built to grow without rewiring.

## The rule that makes it safe: fail-closed

Now the part that matters most. Once the checks have voted, how does the engine combine them?

In strict precedence:

```
deny  ▶  then needs_approval  ▶  then allow  ▶  else (nobody vouched) → DENY
```

Read that last clause carefully, because it's the difference between security theatre and a real wall:

- **Any deny wins.** One check saying "no" overrides every check saying "yes." Deny-list beats allow-list, always.
- **If a check throws an error, that's a deny.** Ambiguity is not resolved in the agent's favour.
- **If *no* check affirmatively permits the action, it's denied.** Silence is not consent. The engine only lets through what something explicitly vouched for.

This is **fail-closed** design, and it's the inverse of how most software behaves. Normal systems fail *open* — when something goes wrong, they tend to let the request through and log an error. A security boundary must do the opposite: when in doubt, deny. A bug, an unhandled case, a malformed policy, a check that crashes — every one of those resolves to *no*. The worst case is an agent that's too restricted, never one that's quietly too free.

For the engineers reading: the real thing is about 150 lines. The core is a loop that collects decisions, scans for a `deny`, then a `needs_approval`, then an `allow`, and falls through to `deny` if the list is empty. That's it. The *power* isn't in cleverness — it's in the discipline of the precedence and the refusal to ever default to "allow." Simplicity is a feature here: a wall you can read in one sitting is a wall you can trust.

## Not every answer is yes or no

A binary allow/deny would be too blunt for real work, so there's a third verdict: **needs_approval.** Some actions aren't forbidden, but they're too consequential to happen on an agent's say-so — the first active scan against a target, say, or an action outside an already-authorised scope. These don't get blocked; they get *paused* and routed to a human.

This is how you keep an agent useful without handing it a blank cheque. The routine 95% flows freely; the consequential 5% waits for a person. And critically, "consequential" is defined in policy, in code — not left to the agent's judgment about when it should ask permission.

## And every decision is written down

There's one more thing the engine does on *every* evaluation, allow or deny: it appends the decision to an **append-only audit ledger** — the action, the agent, the profile, the verdict, and the reason.

This closes the loop on the governance problem from Article 1. "Can you reconstruct *why* an agent did something, six months later, for an auditor?" With the engine, the answer is yes by construction, because there is no path to an action that doesn't pass through the gate, and no decision at the gate that isn't logged. The audit trail isn't a feature bolted on the side; it's a byproduct of the one chokepoint every action must cross.

## Why this shape matters

Step back and notice what the architecture buys you:

- **Enforcement is central, not scattered.** One engine, one gate, one precedence rule — not safety logic sprinkled across dozens of tools, each a chance to get it wrong.
- **It's generic.** The engine has no idea whether the agent is doing penetration testing or processing invoices. It judges *actions against a profile*. Change the agent, change the profile; the wall is the same wall.
- **It's extensible without being fragile.** New controls are additive and abstaining, so the surface area for new bugs is tiny.
- **It's honest.** Because the default is deny and every decision is logged, the system can't quietly do the wrong thing. If it's wrong, it's wrong in the safe direction, and there's a record.

This is what it means to put the rule in the wall instead of the prompt. The agent can be as creative, persuasive, or compromised as you like. It still can't call a tool it wasn't granted, run a command outside its sandbox policy, or write to memory it isn't allowed to touch — not because it was asked nicely, but because the only door is the gate, and the gate answers to code.

**AgentFortress** is heading to GitHub. In the next article I'll stay inside the walls and look at a specific, nastier problem the engine was built to survive: **prompt injection** — what happens when the untrusted content an agent reads is *trying* to rewrite its instructions, and how the Prompt Firewall governs the words before they ever reach the model.

*If you're building or governing agents, I'd like to hear how you're drawing this line today — in the prompt, or in the runtime? The comments are open.*
