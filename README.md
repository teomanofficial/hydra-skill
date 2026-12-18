# Hydra

A skill for Claude Code that tests an idea before you act on it, and keeps score of how
well it did.

Cut one head of the Hydra and two grow. Here every outcome of an idea grows two: a good
one and a bad one. The tree puts the bad follow-ups of an idea on the table before
anything is spent on it. Every run is saved. Later you say what really happened, and what
the tree missed becomes a note the next run reads.

```
Idea: Send a cold email to the list of 300 today
Level: standard · tag: email.cold

The list (addresses collected 4 months ago)
├─ [+5 high] The list is ready and goes out today
│  └─ [-8 medium] Old addresses bounce and the domain's reputation drops
│        action (prevent): verify the addresses before sending
│        signal: more than 5 in 100 bounce
└─ [-5 medium] It reaches the wrong people and nobody replies
   └─ [-8 low] It is marked as spam and later sends suffer too
         action (reduce): start with 50 addresses on day one
         signal: more than 1 spam complaint in 1,000

What changed: verification added before sending, day one limited to 50 addresses.
Decision: go, with the changes
Saved: run 1
```

It is one method for everything: code, an email, an ad, a post, a price, a plan.

## What a run does

1. Reads the notes that earlier runs left for this kind of work.
2. Names two alternatives. One of them is always "do nothing".
3. Splits the idea into two to six parts.
4. Opens a tree for each part. Every outcome gets at most one good and one bad follow-up,
   ten levels deep at most. Most branches stop at level 2 to 4.
5. Scores every outcome from 1 to 10 and gives it a probability band: low, medium, high or
   unknown. No invented percentages.
6. Puts an action and a signal on every bad outcome that scores 7 or more or that cannot
   be undone. The signal is something you can check later: a number, a log line, a reply.
   The store refuses a run that leaves one out.
7. Changes the work, then looks again at the parts that changed. Three rounds at most.
8. Shows the whole tree, what changed and a decision, and saves the run.

## How it learns

A saved run is a list of predictions. When you know how it went, you tell it:

```
hydra: the bounces happened, 14 addresses. No spam complaints, we started with 50.
We missed one thing: the sender name was still the old company name.
```

- Each outcome in the tree is marked as happened or did not happen. For one that did not
  happen it records whether the action was taken. Taken means the risk was prevented. Not
  taken means the tree raised a false alarm.
- A bad outcome that happened and was not in the tree is a miss. A miss becomes a note:
  what goes wrong, and what catches it.
- A note starts as a candidate. It becomes active when evidence from two different runs
  backs it. Active notes are read at the start of every run with a matching tag.
- A note is retired when it raised false alarms in 3 runs and was right in fewer, or when
  it was read in 10 runs with a recorded outcome and matched in none. When the entry that
  caused this is corrected, the note comes back.
- A note you dictate yourself is active at once and is never moved automatically.
- Only what you said or what was measured counts as evidence. The agent's own opinion is
  stored and never counted.

`metrics` gives the score: of the bad outcomes that really happened, how many the trees
had foreseen, how many they missed, how many were prevented, and how many were false
alarms.

It learns only from outcomes you record. A run nobody comes back to teaches it nothing.

## Install

You need Claude Code and Python 3.9 or newer. The script uses the standard library only.

```bash
git clone https://github.com/teomanofficial/hydra-skill ~/.claude/skills/hydra
```

Start a new Claude Code session. The skill is listed as `hydra`.

To use it in one project only, clone it into `.claude/skills/hydra` inside that project.
To update it:

```bash
git -C ~/.claude/skills/hydra pull
```

To remove it, delete that folder. Your runs stay in `~/.hydra` until you delete that too.

Hydra is a plain Agent Skill: a `SKILL.md` and one script. An agent that reads that format
and can run `python3` can use it. It has been tested with Claude Code only.

## Use

It runs only when you ask for it by name. That is on purpose. A run takes a few minutes of
the agent's work, so you decide when an idea is worth one. Claude Code asks before it runs
the script, as it does for any shell command.

```
hydra this: send a cold email to our list of 300 today
/hydra deep: move the billing tables to the new database this weekend
hydra quick: rename the pricing page from "Plans" to "Pricing"
```

Later, in any session:

```
hydra: the launch email. 14 bounced, no spam complaints. We missed the sender name.
hydra: note this down. A discount in the first email reads as spam.
hydra: how well is it doing?
```

| Level | When | Size |
|---|---|---|
| quick | Small, cheap to undo | about 15 outcomes, 2 levels |
| standard | It goes out to people or costs money | about 30 outcomes, up to 4 levels |
| deep | Hard to undo or expensive | about 60 outcomes, up to 10 levels on the riskiest path |

## Where your data lives

In one SQLite file on your machine: `~/.hydra/hydra.db`. The script sends nothing
anywhere. Set `HYDRA_HOME` to keep the file in another folder.

- Back it up by copying the file.
- Start over by deleting it.
- Read it yourself with the commands below or with any SQLite tool.

The agent you run Hydra with still sees what you type into it, as it always does.

## The script by hand

```bash
python3 ~/.claude/skills/hydra/hydra.py runs
python3 ~/.claude/skills/hydra/hydra.py tree 1
python3 ~/.claude/skills/hydra/hydra.py notes all
python3 ~/.claude/skills/hydra/hydra.py metrics
```

| Command | What it does |
|---|---|
| `context <tag> "<idea>" [project]` | The notes a run reads before it opens the tree |
| `save [file]` | Save a run. JSON on stdin or in a file |
| `tree <id>` | A saved run as a tree. Each line ends with its node id |
| `run <id>` | The same run as JSON |
| `outcome <id> [file]` | Record what really happened |
| `note [id] [file]` | Add a note, or change note `<id>` |
| `notes [active\|candidate\|retired\|all] ["words"]` | List notes |
| `runs [open\|resolved\|all] ["words"]` | List runs, newest first |
| `metrics` | The scorecard |

Exit code 0 means done, 1 means the request was refused and nothing was saved (the answer
says why), 2 means the store itself could not be opened or written.

## The rules in numbers

| Rule | Value |
|---|---|
| Follow-ups of one outcome | one good and one bad at most |
| Depth of a tree | 10 levels |
| Size of one run | 120 outcomes |
| A bad outcome needs an action and a signal | score 7 or more, or cannot be undone |
| Acted on whatever its probability | score 9 or 10, or cannot be undone |
| Rounds | 3 |
| Notes read by a run | 8 active and 3 candidates, closest tag first |
| A candidate becomes active | evidence from 2 runs |
| A note is retired | false alarms in 3 runs and more of them than hits, or read in 10 checked runs with no match |

`SKILL.md` is the method as the agent reads it. Change it to change how a run goes.

## What it does not do

- The tree is written by a language model. It can miss things and it can score them
  wrong. The scorecard is there to show how often.
- It does not start by itself and it does not watch your work. You ask, it runs.
- `source` and `actor` are bookkeeping, not security. The script trusts whoever runs it on
  your machine.
- There is no sync between machines. It is one file.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests need nothing but Python. They also run every example in `SKILL.md` as written,
against an empty store.

## License

MIT. See [LICENSE](LICENSE).
