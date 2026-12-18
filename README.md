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

## On this page

- [How to read a tree](#how-to-read-a-tree)
- [How it works, on one idea from start to finish](#how-it-works-on-one-idea-from-start-to-finish)
- [A real run](#a-real-run): the tree behind a cold email campaign, in four pictures
- [More examples](#more-examples): a new feature and paid creator videos in pictures,
  then a rename, a database move, an ad, a Reddit post, a win-back email, an open source
  release, a Friday deploy, a hire
- [How it learns](#how-it-learns)
- [Install](#install) and [Use](#use)
- [Where your data lives](#where-your-data-lives)
- [The script by hand](#the-script-by-hand)
- [The rules in numbers](#the-rules-in-numbers)
- [What it does not do](#what-it-does-not-do)

## How to read a tree

```
└─ [-8 medium] Old addresses bounce and the domain's reputation drops
      action (prevent): verify the addresses before sending
      signal: more than 5 in 100 bounce
```

| Piece | What it says |
|---|---|
| `-` or `+` | A bad outcome or a good one |
| `8` | How bad or how good, from 1 to 10 |
| `medium` | How likely: `low`, `medium`, `high`, or `unknown` when there is no basis to say |
| The indent | This outcome follows from the one above it |
| `action` | What changes now because of this outcome |
| `signal` | What you can check later to know whether it happened |
| `(cannot be undone)` | Once it happens there is no way back |

## How it works, on one idea from start to finish

You type one line:

```
hydra this: raise the Pro plan from $29 to $39 a month next Monday
```

### 1. It reads what earlier runs learned

Before anything else the run asks the store for notes about this kind of work. On a first
run there are none. Step 10 below shows what happens when there is one.

### 2. It names two other things you could do

One of them is always "do nothing". They get no tree, only a verdict at the end. This
stops a run from polishing the first idea when a different one is better.

```
- Do nothing
- Leave Pro at $29 and add a $49 plan above it
```

### 3. It splits the idea into parts

An idea is several separate bets. Each part gets its own tree.

```
Customers who already pay
New signups
The announcement
```

### 4. Each part grows, two heads at a time

For a part the run writes the first good outcome and the first bad outcome.

```
New signups
├─ [+6 medium] A higher price reads as a more serious product
└─ [-7 medium] Fewer trials turn into paid and total revenue goes down
      action (detect): Show $39 to half of the new visitors for two weeks before the switch
      signal: Trials that turn into paid drop by more than a quarter against the $29 half
```

Then it asks the same two questions of every outcome: if this happens, what good follows,
and what bad follows? Each outcome gets one of each at most.

```
New signups
├─ [+6 medium] A higher price reads as a more serious product
│  └─ [-5 medium] It works too well with bigger teams: they ask for invoices, seats and
│          support we do not have
└─ [-7 medium] Fewer trials turn into paid and total revenue goes down
   │  action (detect): Show $39 to half of the new visitors for two weeks before the switch
   │  signal: Trials that turn into paid drop by more than a quarter against the $29 half
   └─ [+5 medium] The test tells us the right price for the cost of two weeks
```

Two things to notice:

- **The good outcome has a bad follow-up.** "What if this works extremely well?" is
  asked every time. Here a higher price pulls in bigger teams who expect things the
  product does not have. Nobody looks for trouble behind good news, which is why it is
  found there.
- **The bad outcome has a good follow-up.** It is opened only when it gives a way out or
  a cheap lesson. Here the test that catches the problem also finds the right price.

A branch stops when it repeats something already in the tree, when the link to the
outcome above it is a stretch, or when nothing further down could change the decision.
Nothing is invented to fill the tree.

### 5. Every outcome gets a score and a probability

| Score | Good | Bad |
|---|---|---|
| 1-2 | a nicety | cosmetic, nobody is hurt |
| 3-4 | useful | annoying, fixed the same day |
| 5-6 | a clear gain | a real loss of time, money or a chance; fixable |
| 7-8 | a big advantage | serious damage: money, reputation, an account, days of work |
| 9 | a strategic win | critical, hard to undo |
| 10 | changes the game | ends the thing: a ban, data gone, legal trouble |

The probability is a band, never a percentage somebody made up. A number that was really
measured goes into the text of the outcome.

### 6. A serious bad outcome gets an action and a signal

Every bad outcome that scores 7 or more, or that cannot be undone, must carry an action
and a signal. The store refuses a run that leaves one out.

A signal is something you can check later. It is how the outcome is matched to this line
of the tree afterwards.

| Not a signal | A signal |
|---|---|
| People may dislike the new price | More than 5 in 100 paying customers cancel within 30 days |
| The move might lose data | A row count that differs between old and new for any table |
| The ad could get us in trouble | The ad is rejected in review |
| The post might not land well | The post is removed within an hour |

An action is one of five kinds:

| Kind | It means | Example from this page |
|---|---|---|
| `prevent` | Make it not happen | Stop writes while the tables are copied |
| `reduce` | Make it smaller or less likely | Deploy to 1 in 10 visitors first |
| `detect` | See it early | Show $39 to half of the new visitors for two weeks |
| `recover` | Have a way back ready | Rehearse the way back on a copy on Friday |
| `accept` | Take the risk on purpose, and say why | The licence allows a resale |

Two more rules:

- A bad outcome that scores 9 or 10, or that cannot be undone, is acted on however
  unlikely it is. It leads the summary.
- `unknown` probability on a serious outcome means find out first. The action is the
  check that tells you.

### 7. The idea is changed, and the changed part is looked at again

The actions are applied to the idea itself. Here is the first part as it was first
written:

```
Customers who already pay
├─ [+7 high] Revenue per customer goes up by a third from the next bill
│  └─ [-8 medium] Customers on a tight budget cancel in the first month and the gain is gone
│        action (reduce): Keep customers who already pay on $29 for 12 months
│        signal: More than 5 in 100 paying customers cancel within 30 days of the change
└─ [-6 medium] People feel the price was changed behind their back
```

The action on the -8 changes the plan: customers who already pay keep $29 for 12 months.
That is a different idea now, so this part gets a second round:

```
Customers who already pay
├─ [+6 high] New revenue comes from new customers only, and nobody who pays today is
│  │    surprised
│  └─ [-4 medium] The gain arrives slowly, one month of signups at a time
└─ [-5 low] In 12 months the same argument comes back
   └─ [+4 medium] By then a year of numbers shows what customers at $39 do
```

The worst outcome of this part went from 8 to 5. The best went from 7 to 6. The run
checks that too: if the best good outcome loses two points or more to the fixes, it says
so. A run that removes every risk by doing nothing has failed.

Three rounds at most. It stops when the worst remaining outcome stops going down.

### 8. You get the whole tree, what changed, and a decision

```
Idea: Raise the Pro plan from $29 to $39 a month next Monday
Level: standard · tag: pricing

Customers who already pay   (round 1, replaced by a later round)
├─ [+7 high] Revenue per customer goes up by a third from the next bill
│  └─ [-8 medium] Customers on a tight budget cancel in the first month and the gain is gone
│        action (reduce): Keep customers who already pay on $29 for 12 months
│        signal: More than 5 in 100 paying customers cancel within 30 days of the change
└─ [-6 medium] People feel the price was changed behind their back

Customers who already pay   (round 2)
├─ [+6 high] New revenue comes from new customers only, and nobody who pays today is
│  │    surprised
│  └─ [-4 medium] The gain arrives slowly, one month of signups at a time
└─ [-5 low] In 12 months the same argument comes back
   └─ [+4 medium] By then a year of numbers shows what customers at $39 do

New signups
├─ [+6 medium] A higher price reads as a more serious product
│  └─ [-5 medium] It works too well with bigger teams: they ask for invoices, seats and
│          support we do not have
└─ [-7 medium] Fewer trials turn into paid and total revenue goes down
   │  action (detect): Show $39 to half of the new visitors for two weeks before the switch
   │  signal: Trials that turn into paid drop by more than a quarter against the $29 half
   └─ [+5 medium] The test tells us the right price for the cost of two weeks

The announcement
├─ [+4 high] One clear email and the question is settled
└─ [-6 medium] It reads as a price rise with no reason given
   └─ [-7 low] An angry post gets shared and new visitors see it before they see the product
         action (prevent): The email goes out 14 days ahead, from the founder, and says what
           the money pays for
         signal: A public post about the price with more than 50 reactions

What changed: Customers who already pay keep $29 for 12 months. $39 is shown to half of
  the new visitors for two weeks before the switch. Every customer gets an email 14 days
  ahead.
Alternatives:
- Do nothing. Worse. No risk, and the plan stays priced below what it replaces.
- Leave Pro at $29 and add a $49 plan above it. Worse for now. It needs features that
  are not built yet.
Decision: go, with the changes
Saved: run 1
```

The decision is yours. The run says what it would do: `go`, `go, with the changes`,
`stop`, or `undecided` when it is a real toss-up.

### 9. Later, you say what happened

Six weeks on, in any session:

```
hydra: the price change. Nobody cancelled in the first month. The test ran first: 9 in
100 trials paid at $39 against 11 in 100 at $29. The email went out two weeks ahead, four
replies and no public post. We missed one thing: the yearly plan still showed the old
monthly price times 12, and three people paid the wrong amount. Revenue from new
customers is up 22%.
```

The run is found and each thing you said is recorded against the tree. This is the saved
run afterwards, as `hydra.py tree 1` prints it:

```
Run 1   standard   pricing   resolved
Idea: Raise the Pro plan from $29 to $39 a month next Monday
Decision: change
What changed: Customers who already pay keep $29 for 12 months. $39 is shown to half of the new visitors for two weeks before the switch. Every customer gets an email 14 days ahead.

Customers who already pay   (round 1, replaced by a later round)
├─ [+7 high] Revenue per customer goes up by a third from the next bill   #1
│  └─ [-8 medium] Customers on a tight budget cancel in the first month and the gain is gone   #9
│        reduce: Keep customers who already pay on $29 for 12 months
│        signal: More than 5 in 100 paying customers cancel within 30 days of the change
└─ [-6 medium] People feel the price was changed behind their back   #2

Customers who already pay   (round 2)
├─ [+6 high] New revenue comes from new customers only, and nobody who pays today is surprised  => happened   #3
│  └─ [-4 medium] The gain arrives slowly, one month of signups at a time   #10
└─ [-5 low] In 12 months the same argument comes back   #4
   └─ [+4 medium] By then a year of numbers shows what customers at $39 do   #11

New signups
├─ [+6 medium] A higher price reads as a more serious product   #5
│  └─ [-5 medium] It works too well with bigger teams: they ask for invoices, seats and support we do not have   #12
└─ [-7 medium] Fewer trials turn into paid and total revenue goes down  => did not happen, action taken   #6
   │  detect: Show $39 to half of the new visitors for two weeks before the switch
   │  signal: Trials that turn into paid drop by more than a quarter against the $29 half
   └─ [+5 medium] The test tells us the right price for the cost of two weeks   #13

The announcement
├─ [+4 high] One clear email and the question is settled   #7
└─ [-6 medium] It reads as a price rise with no reason given   #8
   └─ [-7 low] An angry post gets shared and new visitors see it before they see the product  => did not happen, action taken   #14
         prevent: The email goes out 14 days ahead, from the founder, and says what the money pays for
         signal: A public post about the price with more than 50 reactions

Outside the tree
  MISSED: The yearly plan still showed the old monthly price times 12. Three people paid the wrong amount, 6 of 10   (user)
  result: Monthly revenue from new customers up 22% after six weeks   (user)
```

There are four things that can be recorded about an outcome:

| What you report | How it is stored | What it means |
|---|---|---|
| It happened | `=> happened` | The tree saw it coming |
| It did not happen, and the action was taken | `=> did not happen, action taken` | The risk was prevented |
| It did not happen, and no action was taken | `=> did not happen, no action` | A false alarm, if the tree had called it likely |
| Something bad happened that is not in the tree | `MISSED` | The tree did not see it. This is the most useful one |

The miss becomes a note:

```json
{
  "created_notes": [
    {
      "id": 1,
      "title": "List every place a price is shown before changing it",
      "status": "candidate"
    }
  ]
}
```

A note says what tends to go wrong and what catches it. It starts as a candidate: one run
is not proof.

### 10. The next run reads the note

A month later:

```
hydra quick: add a 20% student discount to the Pro plan
```

This time step 1 finds something:

```json
{
  "notes": [],
  "candidates": [
    {
      "id": 1,
      "title": "List every place a price is shown before changing it",
      "applies_when": "A price change on a product with more than one plan or billing period",
      "evidence_runs": 1
    }
  ]
}
```

The run checks whether the same pattern is present. It is, so the outcome the note warns
about goes into the tree, with an action:

```
Idea: Add a 20% student discount to the Pro plan
Level: quick · tag: pricing

Where the price shows
├─ [+4 medium] Students see their price on the pricing page and sign up without writing to
│       support
└─ [-7 medium] The page shows the discount and another place still charges or prints the
        full price
      action (prevent): Write the list of every place a price is shown, and check each one
        with a test student account
      signal: A charge or a receipt that does not match the pricing page

Who gets it
├─ [+5 medium] Students who start cheap stay when they graduate
└─ [-5 medium] People who are not students take the discount
   └─ [+3 high] A school email address at signup stops most of it

What changed: The list of places a price is shown is written before the discount goes
  live. Students verify with a school email address.
Alternatives:
- Do nothing. Worse. Students keep asking in support and get a manual coupon each time.
Decision: go, with the changes
Saved: run 2
```

Afterwards:

```
hydra: the student discount. The checkout was right, but the receipt email printed the
full price for the first day. The list caught it.
```

That is the second run where the note was right, so it becomes active:

```json
{
  "promoted": [
    {
      "id": 1,
      "title": "List every place a price is shown before changing it",
      "evidence_run_ids": [
        1,
        2
      ]
    }
  ]
}
```

An active note is read at the start of every run with a matching tag.

### 11. The scorecard

```
hydra: how well is it doing?
```

```json
{
  "outcomes": {
    "foreseen": 1,
    "missed": 1,
    "prevented": 2,
    "false_alarms": 0,
    "real_negatives": 2,
    "foreseen_share": 0.5
  },
  "runs": {
    "total": 2,
    "open": 0,
    "resolved": 2,
    "changed": 2,
    "stopped": 0
  },
  "notes": {
    "active": 1,
    "candidate": 0,
    "retired": 0
  }
}
```

Of the 2 bad outcomes that really happened, the trees had foreseen 1 and missed 1. Apart
from those, 2 were prevented by an action and none was a false alarm. With two runs
recorded it is far too early to read much into that.

## A real run

This one is not made up. It was run before a cold email campaign for a product called
Blossom, to three kinds of people: creators, brands and agencies. The run was in Turkish.
The pictures are drawn from the saved tree, with the text translated.

It had five parts. Two of them got a second round: the tree stopped the opening line for
agencies and the link at the end of the email, and both were rewritten.

<p>
  <a href="docs/cold-email/1-creators.png"><img src="docs/cold-email/1-creators.png" width="49%" alt="The tree for a cold email to creators. Good: they see why their best video stood out and reply. Bad: the address in their bio is a collab inbox and the email goes unread."></a>
  <a href="docs/cold-email/2-brands.png"><img src="docs/cold-email/2-brands.png" width="49%" alt="The tree for a cold email to brands. Good: a comparison with a competitor is what the social media manager takes to their boss. Bad: there is no brand list, and the worst outcome is picking the wrong competitor."></a>
</p>
<p>
  <a href="docs/cold-email/3-agencies.png"><img src="docs/cold-email/3-agencies.png" width="49%" alt="The tree for a cold email to agencies, in two rounds. The first opening, we save you time, is struck out. The second opens with a finding about the agency's own client."></a>
  <a href="docs/cold-email/4-ask-and-sending.png"><img src="docs/cold-email/4-ask-and-sending.png" width="49%" alt="The trees for the ask and for sending. Ending the email with a link is struck out and replaced by one question. Under sending, the worst outcomes are a blacklisted domain and a wrong number in the finding."></a>
</p>

What the run changed before a single email went out:

- The email to agencies no longer opens with "we save you time". It opens with a finding
  about the agency's own client.
- The email ends with one question, not with a link.
- No more than 10 emails a day to each kind of reader, and one person per company.
  Agencies and brands wait until the holiday week is over.

The two outcomes drawn in solid red are the ones that lead the summary: the sending
domain gets blacklisted (9, unlikely), and the number in the email is wrong (8).

## More examples

Each one is here because it shows a different thing the method does. Every tree in this
section and in the walk-through above was saved with the real script, so each one passes
the rules the store checks.

### A new feature, cut to half before it is built

`hydra this: build team invites this sprint, so a customer can bring colleagues into their account`

<p>
  <a href="docs/team-invites/1-what-we-build.png"><img src="docs/team-invites/1-what-we-build.png" width="49%" alt="The tree for what gets built, in two rounds. The first plan, four roles, is struck out: two weeks become six, and in the rush a missed check lets a member delete the whole account. The second plan is two roles, owner and member."></a>
  <a href="docs/team-invites/2-bill-and-invite.png"><img src="docs/team-invites/2-bill-and-invite.png" width="49%" alt="The trees for the bill and for the invite. Bad outcomes: an owner invites ten people and finds a bill ten times what they expected, and an invite goes to a mistyped address so a stranger gets into the account. Each has a fix and a signal."></a>
</p>

The plan was four roles in one sprint. The worst outcome sat two steps down the bad side:
the sprint runs late, and in the rush one screen misses its permission check. It cannot
be undone, so it was acted on although it was called unlikely. The fix for the step above
it, two roles in place of four, is what made it small enough to test every route.

The second picture is the part of a feature that is not code. A seat that is paid for
needs the new total shown before the invite goes out, and an invite link needs to stop
working after one use.

### Paying creators for videos about an app

`hydra this: pay 10 creators to post videos about our app this month`

<p>
  <a href="docs/paid-creators/1-who-we-pay.png"><img src="docs/paid-creators/1-who-we-pay.png" width="49%" alt="The tree for who gets paid, in two rounds. The first plan, ten creators picked by follower count, is struck out: followers are not views, and the month's budget can be gone on ten videos that did not work. The second plan pays three creators first, picked by their usual views."></a>
  <a href="docs/paid-creators/2-script-and-after.png"><img src="docs/paid-creators/2-script-and-after.png" width="49%" alt="The trees for what the creators say and for what happens after posting. Bad outcomes: a scripted video sounds like an advert, a creator promises something the app does not do, and the video is run as an ad the creator never agreed to. Each has a fix and a signal."></a>
</p>

Two changes came out of the first picture: who is picked, and how many are paid before
anything is known. The second picture has the outcome nobody plans for because it sits
behind good news: a video works, it is run as a paid ad, and the creator never agreed to
that. One sentence in the agreement covers it.

### A small thing stays small

`hydra quick: rename the pricing page from "Plans" to "Pricing"`

```
Idea: Rename the pricing page from "Plans" to "Pricing"
Level: quick · tag: product.copy

The menu
├─ [+3 high] Visitors find the page under the word they look for
└─ [-2 low] Returning customers look for "Plans" once and then find it

The address
├─ [+2 low] The page shows up for searches that say "pricing"
└─ [-4 medium] Old links to /plans in emails and blog posts stop working
   └─ [+2 high] A redirect is five minutes of work and fixes all of them

What changed: A redirect from the old address is added in the same change.
Decision: go
Saved: run 3
```

Nothing scores above 4, so nothing needs an action. A run does not have to find a
problem.

### Something that cannot be undone

`/hydra deep: move the billing tables to the new database this weekend`

```
Idea: Move the billing tables to the new database this weekend
Level: deep · tag: code.migration

The copy
├─ [+7 high] Billing queries get faster and the old server can be switched off
│  └─ [-6 medium] The old server is switched off and a forgotten job was still writing to it
│        action (detect): Leave it running read-only for 14 days and log every connection
│        signal: Any connection in that log after day one
└─ [-9 low] Rows written during the copy are lost and invoices go out wrong
   │     (cannot be undone)
   │  action (prevent): Stop writes for the copy, then compare the row count and the sum of
   │    amounts of every table before the switch
   │  signal: A row count or a sum that differs between old and new for any table
   └─ [-8 low] Customers are charged twice before anyone notices
         action (detect): Hold the first billing run after the move until a person has read
           it
         signal: Any customer with two charges on the same day

The switch
├─ [+6 high] One short window on Saturday night and it is done
└─ [-7 medium] Something fails at 2 a.m. and there is no way back
   │  action (recover): Write the way back and rehearse it on a copy on Friday
   │  signal: The rehearsal fails or takes more than 15 minutes
   └─ [-8 unknown] Going back loses what was written after the switch
         action (detect): Find out first: on the copy, write rows after the switch, go back,
           and count them
         signal: Rows written after the switch are missing after going back on the copy

What changed: Writes stop during the copy and every table is compared before the switch.
  The way back is rehearsed on Friday. The first billing run after the move is held and
  read by a person.
Alternatives:
- Do nothing. Worse. The old server is out of support in March.
- Move one table a week over a month. Safer for each step, but billing would read from
  two databases for a month. Worse.
Decision: go, with the changes
Saved: run 4
```

The -9 is called unlikely and it still leads the list, because it cannot be undone. The
last outcome has `unknown` probability: nobody knows whether going back keeps the new
rows, so the action is to find out on a copy before the weekend.

### The fix costs some of the good

`hydra this: launch the new video ad that opens with "Lose 5 kg in 30 days"`

```
Idea: Launch the new video ad that opens with "Lose 5 kg in 30 days"
Level: standard · tag: ads

The first line   (round 1, replaced by a later round)
├─ [+7 medium] A number in the first second stops the scroll
│  └─ [-6 medium] It brings people who want a quick fix, and they leave after a week
└─ [-9 medium] The platform rejects the ad for a health claim and puts a warning on the
   │    account
   │  action (prevent): Replace the promise with what the app does
   │  signal: The ad is rejected in review, or the account gets a policy warning
   └─ [-10 low] More rejections follow and the ad account is closed  (cannot be undone)
         action (prevent): No promised result in any ad. Each one is read against the policy
           before upload
         signal: A second policy warning within 30 days

The first line   (round 2)
├─ [+5 medium] Still a number in the first second, and one the app keeps
└─ [-4 medium] It stops fewer people than a number about weight

What changed: The first line is now "Your week of meals planned in 2 minutes". The best
  good outcome lost two points: the new line stops fewer people. That is worth it
  against losing the ad account.
Alternatives:
- Do nothing. Worse. The current ad has run for six weeks and its cost per signup is
  climbing.
- Keep the line and add "results vary" in small print. Worse. The platform reads the
  claim, not the small print.
Decision: go, with the changes
Saved: run 5
```

The new first line is safer and weaker. The run says so in plain words: the best good
outcome went from 7 to 5. You decide whether that trade is worth it.

### A post that does too well

`hydra quick: post our launch story in r/startups today`

```
Idea: Post our launch story in r/startups today
Level: quick · tag: content.reddit

The post
├─ [+6 medium] People who build the same kind of thing read it and try the product
│  └─ [-5 medium] It does well and 200 comments want an answer on a working day
└─ [-7 high] It reads as an advert, the moderators remove it and the account is marked
   │  action (prevent): Read the rules of the subreddit first. Write lessons with numbers,
   │    and keep the link out of the post
   │  signal: The post is removed within an hour
   └─ [+3 high] A removed post costs one day and shows what that subreddit accepts

What changed: The post is rewritten as three lessons with numbers. The link goes in a
  comment, and only if somebody asks. It goes up on Saturday morning, when there is time
  to answer.
Decision: go, with the changes
Saved: run 6
```

Two changes came out of this. One from the bad outcome, the rewrite. One from the bad
side of the good outcome: if it does well it needs a free day, so it moved to Saturday.

### The answer is stop

`hydra this: email all 4,000 past trial users a 50% discount tomorrow`

```
Idea: Email all 4,000 past trial users a 50% discount tomorrow
Level: standard · tag: email.winback

The list
├─ [+6 low] A few hundred come back and pay
└─ [-8 high] Most of them never agreed to marketing email, and the complaints lower the
   │    sender reputation
   │  action (prevent): Write only to people who ticked the box at signup
   │  signal: More than 1 complaint in 1,000 emails
   └─ [-9 medium] Password resets and receipts start landing in spam for every customer
         action (prevent): Marketing email leaves from its own subdomain, never from the one
           that sends receipts
         signal: Opens of receipt emails drop by a third

The offer
├─ [+5 medium] Half price gets people to open the email who would not have
│  └─ [-6 medium] They pay half for good and tell others to wait for the next discount
└─ [-5 medium] The people who left over a missing feature come back, find it still missing
        and leave again

What changed: Stopped. The second alternative does the same job with a tenth of the
  risk.
Alternatives:
- Do nothing. Worse. Nobody comes back, and we never learn why they left.
- Write to the 300 who used the product at least three times. No discount, one question:
  what stopped you? Better. They know us, the list is small enough to answer by hand,
  and the replies say what to fix.
Decision: stop
Saved: run 7
```

Both serious outcomes have a fix, but the fixes shrink the list to the few who agreed to
marketing email, and one of the alternatives does the same job better. So the run says
stop.

### A risk taken on purpose

`hydra quick: publish the tool as open source under the MIT licence`

```
Idea: Publish the tool as open source under the MIT licence
Level: quick · tag: plan

The licence
├─ [+7 medium] People use it, report what breaks and send fixes
│  └─ [-4 medium] Issues and questions take an evening a week
└─ [-7 low] Somebody repackages it and sells it under another name
      action (accept): The licence allows it. Being used widely is worth more here than
        being in control
      signal: A paid copy shows up in a search for the name

What changed: Nothing changed. One risk is accepted on purpose.
Decision: go
Saved: run 8
```

`accept` is a valid action. The run still writes down the signal, so you know when the
thing you accepted has happened.

### What you give up by waiting

`hydra quick: deploy the new checkout on Friday at 5 p.m.`

```
Idea: Deploy the new checkout on Friday at 5 p.m.
Level: quick · tag: code.deploy

The timing
├─ [+4 high] Weekend shoppers get the new checkout two days sooner
└─ [-8 medium] It breaks on Saturday and nobody is at a keyboard until Monday
   │  action (reduce): Deploy on Monday at 10 a.m., to 1 in 10 visitors first
   │  signal: More than 1 in 100 checkouts fail in the first hour
   └─ [+3 high] Waiting costs two days of the new checkout and nothing else

What changed: It goes out on Monday at 10 a.m., to 1 in 10 visitors first.
Decision: go, with the changes
Saved: run 9
```

The good follow-up under the bad outcome prices the fix: waiting until Monday costs two
days and nothing else.

### A plan with people in it

`hydra this: hire a freelancer to build the mobile app`

```
Idea: Hire a freelancer to build the mobile app
Level: standard · tag: plan.hiring

The work
├─ [+7 medium] The app ships in two months while I keep working on the web product
│  └─ [-6 medium] It ships, and after that every small fix needs the freelancer again
└─ [-7 medium] The code arrives and nobody here can change it
      action (reduce): They work in our repository with our tools, and walk me through the
        week's code every Friday
      signal: After week two I cannot make a small change myself

The money
├─ [+5 high] A fixed price, so the cost is known on day one
└─ [-6 medium] The work grows past what was agreed and the price doubles
   └─ [+4 medium] A written list of screens in the contract settles most of those arguments

What changed: The contract lists the screens. The freelancer works in our repository and
  walks me through the week's code every Friday.
Alternatives:
- Do nothing. Worse. A third of the visitors are on a phone and the web app is hard to
  use there.
- Build it myself over six months. Worse. The web product stands still for half a year.
Decision: go, with the changes
Saved: run 10
```

Nothing here is about code or email. The method is the same: parts, two follow-ups, a
score, an action with a signal.

## How it learns

A saved run is a list of predictions. When you know how it went, you tell it:

```
hydra: the bounces happened, 14 addresses. No spam complaints, we started with 50.
We missed one thing: the sender name was still the old company name.
```

- Each outcome in the tree is marked as happened or did not happen. For one that did not
  happen it records whether the action was taken. Taken means the risk was prevented. Not
  taken, on an outcome the tree had called likely, means the tree raised a false alarm.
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

You can also give it a note directly:

```
hydra: note this down. A discount in the first email reads as spam.
```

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

To test an idea:

```
hydra this: send a cold email to our list of 300 today
hydra this: raise the Pro plan from $29 to $39 next Monday
hydra this: hire a freelancer to build the mobile app
/hydra deep: move the billing tables to the new database this weekend
hydra quick: rename the pricing page from "Plans" to "Pricing"
hydra quick: deploy the new checkout on Friday at 5 p.m.
```

You can also hand it a piece of work and ask for the changed version back:

```
hydra this email before I send it: (paste the email)
hydra this plan: (paste the plan)
```

Later, in any session:

```
hydra: the launch email. 14 bounced, no spam complaints. We missed the sender name.
hydra: the price change. Nobody cancelled. We missed the yearly plan page.
hydra: note this down. A discount in the first email reads as spam.
hydra: show me the open runs
hydra: how well is it doing?
```

| Level | When | Size |
|---|---|---|
| quick | Small, cheap to undo | about 15 outcomes, 2 levels |
| standard | It goes out to people or costs money | about 30 outcomes, up to 4 levels |
| deep | Hard to undo or expensive | about 60 outcomes, up to 10 levels on the riskiest path |

The sizes are ceilings, not targets. A smaller tree that says everything is the better
one.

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
