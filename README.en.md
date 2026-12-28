# Structural Intervention Engine (SIE)

[日本語](README.md)

[![test](https://github.com/boijaaa/Structural-Intervention-Engine/actions/workflows/test.yml/badge.svg)](https://github.com/boijaaa/Structural-Intervention-Engine/actions/workflows/test.yml)

**A tool for finding what to change next so that something new happens.**

You describe a situation in JSON (the feelings of a story's characters, the state of a team, the state of a codebase)
as variables between 0 and 1 and arrows of influence (+/−).
SIE simulates every change you allow, predicts the ripple effects, and proposes moves
**in the order most likely to cause a change you have not seen yet**.
When no new kind of change is left, it stops by itself.
If you rate each result from 1 to 5 for how interesting it was, it learns your taste.

Python 3.10 or later. No external libraries, API keys or network access.

> The program prints its messages and prompts in Japanese. This page explains each one where it appears.

## What it is for

| Use | Example | Included file |
|---|---|---|
| **Story and plot design** | Which should come first, praise or rejection, if the protagonist is to start investigating and fall behind at work? Try out chains of motives | `examples/feedback.json` |
| **What-if analysis for teams and software** | If you rush optimization, how far does technical debt grow? Does cutting the link to debt help? | `examples/domain_transfer.json` |
| **Analyzing instructions given to an AI (research)** | Encode a series of instructions to a creative-writing AI as state → intervention → result, and see which ones moved the story | `examples/operator_and_mark.json` (`python -m sie.beats examples/operator_and_mark.json`) |
| **Systems-thinking classes and workshops** | After drawing a causal loop diagram, discuss where to push to move the whole system (leverage points), with concrete candidates | Your own JSON |

## Try it in 30 seconds

```sh
python -m sie.sesm examples/domain_transfer.json
```

```
実行 accelerate 新規性 1.0 予測値 0.441
実行 decouple_debt 新規性 1.0 予測値 0.368
実行 optimization_pressure:-0.25 新規性 0.889 予測値 0.32
実行 couple_reduce_debt 新規性 0.636 予測値 0.169
実行 optimization_pressure:-0.25 新規性 0.571 予測値 0.012
保留 optimization_pressure:+0.25 新規性 0.125 予測値 -0.176
exploration_saturated 学習件数 0
```

実行 = executed, 保留 = held back, 新規性 = novelty, 予測値 = predicted value, 学習件数 = number of ratings learned.

It tries structurally different moves in turn ("rush optimization", then "cut the link to debt", and so on)
and stops once nothing new is left.
`optimization_pressure:-0.25` appears twice, but the state just before it differs each time,
so the shape of the resulting change (its structural pattern) differs too. It is not the same change repeated.
The score breakdown and ripple path of every candidate are saved in `trace.json`.

> The rating log format changed in v0.3.0. Old `ratings.jsonl` files can still be loaded, but
> anything learned for removed features (such as `bias`) is discarded, and only what was learned for the remaining features
> (the individual metrics and novelty) carries over, as computed by the old method. Please collect your ratings again.

## Comparison with other strategies

```sh
python -m benchmarks.compare examples/explore.json examples/domain_transfer.json examples/feedback.json
```

This counts, on the same examples, how many kinds of structural pattern each strategy found and how many moves it wasted on changes already seen (up to 8 moves).

| Example | Strategy | Moves | Kinds found | Wasted moves |
|---|---|---|---|---|
| domain_transfer | sie.sesm (with stopping rule) | 5 | 5 | 0 |
| domain_transfer | sie.cli (v0.1 fixed score, with stopping rule) | 3 | 3 | 0 |
| feedback | sie.sesm (with stopping rule) | 5 | 5 | 0 |
| feedback | sie.cli (v0.1 fixed score, with stopping rule) | 8 | 6 | 2 |

If forced to play all 8 moves without stopping, sie.sesm finds as many kinds as the v0.1 fixed score or slightly fewer
(6 versus 7 on domain_transfer). It finds more than a fixed priority order, always taking the largest ripple, or choosing at random.
The strength of sie.sesm is less in finding many patterns than in **wasting no moves and stopping when it has finished finding them**.
The script prints the full results.

## Exploring while the mood rotates (sie.cyclic)

sie.sesm picks the single highest-scoring move each time.
sie.cyclic adds a layer of "mood poles" on top. The mood is never fixed to one pole; the poles take turns choosing the moves.

```sh
python -m sie.cyclic examples/domain_transfer.json --seed 3
python -m sie.cyclic examples/operator_and_mark.json --beat 30
```

What happens on each move:

1. **Poles are extracted automatically.** Changes with a similar shape (which variables went up, which went down) are linked, and each connected cluster becomes one pole. This is done separately for each character
2. **A pole is drawn by lot.** Among the structurally new moves in that pole, the highest-scoring one is played
3. **The pole weights P shift.** The drawn pole gets a little stronger, rotation brings another pole forward, and poles that have grown too strong are held down. The poles sit in a ring in descending order of P, and neighbors are smoothed together. The ring is re-sorted on every move
4. **Closing moves are removed.** A move that would suddenly close the gap in `pairs` (belief versus reality) is dropped from the candidates before it can be played. If the gap has closed slowly, the pole weights are flattened again
5. **It stops** when no pole has a structurally new move left

The way P moves comes from the author's separate study, Controlled Reinforced Selection Dynamics (rotation, reinforcement, correction of bias, immunity, hysteresis, group synchronization), applied in the order of Rotating Sushi Dynamics.

Starting just before beat 30 of `examples/operator_and_mark.json`, eight poles are extracted (three for a, five for b).
When the pole layer alone was run for 400 moves, all eight reached the front at least once, and the front changed hands about 60 times (seeds 0–2).

Re-sorting the ring by P was also compared with leaving it unsorted (average over seeds 0–19).

| Ring | Weight of the last-place pole | Changes at the front |
|---|---|---|
| Re-sorted | 0.0074 | 65 |
| Not re-sorted | 0.0070 | 50 |

Re-sorting does almost nothing to bring the last-place pole back. What changes is how often the front changes hands.

Because poles are drawn by lot, the same `--seed` gives the same result and a different one gives a different result.
This is a mechanism for exploring a hand-written graph. It does not measure or predict anyone's actual moods.

## Moving the mood by the phases of the moon (sie.lunation)

The Lunation Engine replaces only the way sie.cyclic turns the mood.
Rotation gradually holds down a mood that has grown strong. This one lets everything build up, then flushes it all at once.

```sh
python -m sie.lunation examples/operator_and_mark.json --beat 30
```

One move counts as two days, and a cycle takes about 28 days. The length varies each time (21–35 days).

1. **New moon**: the accumulated weight is flushed and the poles return to nearly even. The previous lead starts out weakened
2. **First quarter**: several poles grow, and the gaps between them widen
3. **Full moon**: the pole that has grown the most becomes the lead
4. **Last quarter**: the lead stays on. It strengthens in an arc, then falls away into the next new moon

If the story starts to close, it returns to the new moon without waiting for the schedule.

These are averages over seeds 0–59, for 12 moves starting just before beat 30 of `examples/operator_and_mark.json`.
"Lottery" means drawing evenly, without moving the pole weights.

| How the mood moves | Poles visited | Share of moves staying on the same pole |
|---|---|---|
| sie.cyclic (rotation) | 4.4 | 24% |
| Lottery | 5.6 | 14% |
| sie.lunation (moon) | 5.4 | 26% |

The moon spreads out about as widely as the lottery while lingering about as long as rotation.
It does not find more kinds of change. In small examples with only two poles, new moves run out before one cycle ends, so no difference appears.
Only one large example has been compared.

## Feeding in the other side's reply (--reply)

Normally SIE uses its own prediction as the starting point for the next move. With `--reply`, it pauses after choosing each move
and asks what happened when you tried it on the other side (an LLM, for example). The change you report replaces the prediction as the next starting point.

```sh
python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply
python -m sie.lunation examples/operator_and_mark.json --beat 30 --reply
python -m sie.sesm examples/domain_transfer.json --reply
```

| Input | Meaning |
|---|---|
| `b.lack+2 b.expectation-1` | The variables that moved, with direction and size |
| `b.lack+2 # a phrase you picked up` | Whatever follows `#` is shown to you again at the next move |
| `0` | Nothing moved |
| Enter | No reply (continue with the prediction) |
| `q` | Quit |

- Sizes are on the 0–1 scale for SIE cases, and on the original scale (usually 0–10) with `--beat`
- Variables that did not move as predicted are recorded as `missed`, and movements that were not predicted as `extra`. Predictions smaller than 0.05 (0.5 on a 0–10 scale) are not counted
- Both the change that was tried and the change that actually happened are remembered as already seen
- Replies are saved in `replies.jsonl`, and running again under the same conditions resumes where you left off. Use `--reply-log` for another file name
- Reading the change out of the reply text is a human's job. `--reply` cannot be combined with `--rate`, and sie.cli does not have it

### Leaving a blank (--blank)

If you name variables that may be left unsaid, SIE adds a second version of each ordinary move to the candidates: the same move, but without mentioning that variable.

```sh
python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply --blank a.sincerity b.readiness
```

`a.withhold ?b.readiness` means "do a.withhold, but say nothing about b.readiness".

1. **Open.** The variable's uncertainty is raised (the reverse of `observe`). A blank carries no prediction, so it is never counted as `missed` or `extra`
2. **Wait.** Until the other side fills it, SIE holds back from moves that would change the variable itself
3. **Filled.** When the variable appears in a reply, SIE treats it as filled by the other side, closes the blank and records it under `filled`. If it was mentioned but did not move, write `b.readiness+0`
4. **Open again.** A filled spot can be left blank again in combination with a different move. Combinations already seen have no novelty and are not chosen

The score of a blank is how much the whole graph would move if it were filled (the size of the ripple) multiplied by `opening` (default .15).
Which spot was left blank also counts toward structural novelty. You can leave blanks without `--reply`, but nobody is there to fill them, so they stay open.

Writing `"holes": ["variable", ...]` in the case JSON does the same thing. To decide move by move, write
`"blank": {"variable": 1}` inside `actions`. A locked variable cannot be a blank, because the other side could not fill it.
With `--reply`, variables whose uncertainty is 0.5 or higher from the start are also treated as blanks.

### The about-face (--flip)

This move keeps pushing the same spot to build up a charge, then suddenly turns the other way. It works in both directions: be kind until expectations rise and then push the person away, or stay cold and then suddenly praise them.

```sh
python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply --flip b.expectation b.lack
```

1. **Charge.** SIE remembers how far the chosen variable has moved since the run began. If it moves back along the way, the charge shrinks by that much
2. **Flip.** Once the charge reaches 0.2 (2 on a 0–10 scale), a move that swings the whole charge the other way joins the candidates. Its score is raised by the charge × 0.5
3. **Empty.** After a flip, charging starts over. You cannot flip twice in a row

- Only the side visible to the other person can be flipped. The "reality" side of `pairs` (true feelings and so on) cannot be named, because what turns over is the attitude, not what lies beneath it
- A flip that would suddenly close the gap between belief and reality is removed as a closing move in sie.cyclic and sie.lunation
- Only movement within the current run builds a charge. Anything before `--beat` does not count
- 0.2 and 0.5 are provisional values. Writing `"flips": ["variable", ...]` in the case JSON does the same thing

### Changing one thing and comparing (sie.recast)

This plays the same move in several versions, each changed in exactly one way, and picks out **the changes that appeared in only one of them**. Nothing is averaged.

```sh
python -m sie.recast examples/domain_transfer.json --move accelerate
python -m sie.recast examples/operator_and_mark.json --beat 30 --move a.warm --reply --say no-subject I we Japanese
```

| What changes | Option | Does SIE's calculation alone show a difference? |
|---|---|---|
| Cut one arrow | `--cut source,target` (all of them if you name none) | Yes |
| Do the same thing to another person | `--cast` (when variables share a name, such as `a.x` and `b.x`) | Yes |
| Keep quiet about a variable | `--blank variable` | No. Needs `--reply` |
| Change only the wording you send | `--say name name …` | No. Needs `--reply` |

- Every version starts from the same state and never sees the replies to the others. If the other side is an LLM, send each version in a new conversation
- ここだけ ("only here") marks a change that appeared in that version alone. ここだけ出ない ("missing only here") marks a change that appeared in all the others but not in that one
- Only variables and directions are compared, not sizes. Versions without a reply are left out of the comparison
- Each version is played once, so chance differences are mixed in. If a version interests you, send it again to check
- Results are saved in `recast_trace.json` and replies in `replies-recast.jsonl`

### Replies recorded per beat

In `sie.beats` data, you can write a reply for each beat under `generated`.

```json
"generated": {"by": "model name", "actual": {"b.lack": 2}, "words": "a phrase you picked up"}
```

With `--generated`, beats that have a reply use it in place of the hand-coded actual change.
`words` is treated like a quotation, and `--split` removes it from the public data.

## What it cannot do

- Build a graph from text automatically (a person writes the graph)
- Estimate the psychology of real people (it checks how a hypothesis you set up behaves)
- Discover causal relations from data (for causal inference, use DoWhy or pgmpy)

## How it differs from similar tools

| Tool | Good at | Difference from SIE |
|---|---|---|
| FCMpy (fuzzy cognitive maps) | Ripple effects and what-if on signed graphs | Does not look for what to try next by itself |
| PySD (system dynamics) | Evolution over time of a chosen scenario | No candidate ranking, novelty or stopping rule |
| DoWhy / pgmpy | Estimating intervention effects from data | Not a tool for exploring hand-written hypotheses |

## Related repositories

SIE explores what to change next. The studies below look at what information is needed to judge an intervention, and at how AI tends to choose information.

| Study | Question |
|---|---|
| [NL-SIE](https://github.com/boijaaa/nonlinear-structural-intervention-engine/blob/main/README.en.md) | What information must be kept in memory to choose the right intervention? |
| [Aion–Kairos](https://github.com/boijaaa/Aion-Kairos) (Japanese) | When two predictions agree, what question reveals what both have overlooked? |
| [PSC-AI](https://github.com/boijaaa/psc-ai-benchmark) | When only one record can be kept, how does the way the goal is stated change an LLM's choice? |
| [SSAOM](https://github.com/boijaaa/ssaom-conditional-outcome-benchmark) | How does changing the wording of conditions or the order of rules change the conclusion an LLM picks? |

---

# Detailed specification
## v0.2.0 Exploration and learning from ratings

Python 3.10 or later. No external libraries, network access or API keys. After unpacking, run the commands from the folder that contains this README. On Windows you can also start it with demo.bat.

    python -m sie.sesm
    python -m sie.sesm --rate
    python -m sie.sesm examples/domain_transfer.json --budget 20 --patience 3
    python -m unittest discover -s tests

On your first run, look in trace.json at each candidate's predicted value, the operation chosen, the state before and after, and the structural pattern. The output is overwritten every time. To save under another name, use --output run2.json.

With --rate, you look at each result and rate it from 1 (already known, not interesting) to 5 (a real discovery). Enter skips learning for that result, and q ends the run by hand. Only the ratings are appended to ratings.jsonl. Later runs, automatic ones included, read the same file from the beginning and restore the correction coefficients. For an untrained control experiment, give an unused name such as --log fresh.jsonl. The memory of structures is reset for every run.

### How to read the calculation

1. State transitions are simulated for the existing constrained candidates. A locked variable is fixed; a protected one is penalized for deviating.
2. The directions in which variables moved, the signed edges between variables that changed together, and updates to edges or interpretations form a set. Structural novelty N is 1 minus the highest Jaccard similarity to any past set. Operation names and differences in size are ignored. Synonymous variable names must be unified by hand. Changing together does not by itself establish causation in the real world.
3. The baseline is the old score plus 0.4N − 0.25(1−N). A linear correction over the features (each metric, N, and combinations of operations) is capped at ±0.3, multiplied by N, and added. A move whose structure has already been seen therefore cannot win on taste alone. Ratings 1–5 are converted to −1–1, and the correction coefficients are updated by normalized least mean squares. The predicted value is not a probability.
4. If the highest baseline before correction stays below --threshold (default 0.15) for --patience (default 2) rounds in a row, the last candidate is not executed and exploration_saturated is returned. During that grace period, only candidates with a new structure (novelty above 0) are executed, and if there are none, the round is passed over (held back). Running out of candidates, running out of budget and quitting by hand are recorded separately. Ratings only reorder the candidates; they do not change when the run stops. The stopping conditions are set by hand.

### Moves that lose points to fear (guard)

The more a move invites a reaction, the more points it loses when fear is present. The move itself does not disappear.

    score = original score − threat × habit × echo

- `echo` (per move, 0–1): how readily the move draws a reaction. 0 for just reading, 1 for asking directly
- `guard.threat`: how strong the fear is now / `guard.habit`: how strong the habit of avoiding is
- `guard.echo`: how readily each variable draws a reaction, used for the automatically generated up and down moves

Without `guard`, the calculation is the same as before. threat and habit are hand-written values and do not change during a run.
During the grace period before stopping, moves whose penalty from fear is `--threshold` or more are not executed.
The moves that lost points, and by how much, are recorded under `lowered` in trace.json. See examples/quiet_watch.json for an example.
This has no effect on sie.cli (the fixed-score version).

### Limits of the experiment

examples/explore.json is a hypothetical example that models only the ripple from increased approval to investigation and workload. It is linear, so reducing approval also reduces investigation. A separate path, from disappointment to concentrating on work, is not implemented. The author's own ratings are not included. The input is a hand-made graph; SIE neither extracts it from natural language nor imitates the author's next instruction. What it learns is a correction to how candidates are scored. The coefficients and thresholds are initial values for experiments.

What follows is the specification of the earlier fixed-score version. sie.cli does not use learning.

Experimental **selective exploration in constrained structural space**.
SIE ranks candidate interventions, predicts bounded changes in an explicit
causal graph, and iterates over those predictions. It is a research prototype,
not a validated model of a person's cognition or an autonomous causal discovery system.

## Fixed-score version (sie.cli)

SIE explores what to change next. Domain vocabulary is not built into
the engine; the initial state, constraints and relations are defined in external JSON.

### Running it (Python 3.10 or later, no external dependencies)

From the repository root:

```sh
python -m sie.cli examples/feedback.json --budget 3 --output result.json
python -m sie.cli examples/domain_transfer.json --budget 3
python -m unittest discover -s tests -v
```

Options: `--manual-only` uses only the candidates you specified, `--step` sets the size of change for automatic candidates,
`--threshold` sets the minimum score, and `--budget` sets the maximum number of exploration steps.
The same commands work in Windows PowerShell.

### How the operations map to the code

| Abstract operation | Current implementation |
|---|---|
| Separate | Represent as individual variables; disconnect existing edges |
| Connect | Add directed edges or change their weights with connect |
| Intervene | Change state with deltas; assume lower uncertainty with observe |
| Propagate | Pass the change realized in the previous round along the directed graph |
| Recur | Cycles within a finite horizon; the state after a choice feeds the next exploration |
| Reconstruct | Change which changes are valued with reframe (this does not derive a higher-level graph automatically) |

State variables lie in [0,1], and edges are signed weights in [-1,1].
With namespaces (such as agentA.goal and agentB.goal) you can represent the state of each agent,
but agents' beliefs and utilities are not inferred automatically.
The operator can restrict which variables may be changed directly. A locked variable refuses direct changes
and stays fixed during propagation as well. protected is a soft constraint that
penalizes the final change from the initial state.

### Scoring function

score = .25 N + .15 I + .25 P - .25 (1-H) - .10 C - .20 R

- N: minimum distance from past states (state, graph weights, evaluation frame, uncertainty)
- I: average of the specified reductions in uncertainty. Whether the observation really works has not been measured
- P: the mean of the average peak change along the intervention's trajectory and the average final change weighted by the evaluation frame
- H: how well the protected variables keep their initial state
- C: intervention cost specified in advance
- R: from the number n of past executions with the same operation signature, n / (1+n)

Moves that leave a blank (`blank`) also gain .15 × the size of the blank's ripple.

The weights are provisional and are not coefficients obtained from psychometrics.
The search is a greedy one-step choice and does not compare candidates several moves ahead.
It ends when the score falls below the minimum, when no candidates remain, or when the budget runs out.
Predictions made during evaluation do not alter the running state. The output keeps the order of all candidates,
score breakdowns, reasons for rejection, the results adopted and the propagation process.

### Case studies

feedback.json is a manual abstraction of story instructions 9–15.
Approval and rejection act on the same investigation variable through different motives
and spread to workload. When both interventions are predicted independently from the initial state,
investigation goes 0.300→0.529, workload goes 0.200→0.365, and job commitment stays fixed at 0.900.
This checks how the assumed causal hypothesis behaves; it does not estimate the psychology of a real person.
domain_transfer.json runs the same code on software optimization and technical debt.

### Working with observational data

SIE runs on its own. In the future, measures of difference and omission obtained by comparing several texts
are planned for generating intervention candidates and setting evaluation criteria. Numbers obtained from text similarity
and state variables in the graph mean different things, so do not treat them as the same.

### Next stages of the research

1. Hand-code 40 steps of instructions as prior state, chosen intervention, expected result and actual generated result.
2. Set aside unseen instructions for evaluation, and measure agreement and rank between the candidates and the actual choices.
3. Tune the provisional weights above on training data only, and compare with simple random choice and fixed priority.
4. Introduce the goals, beliefs and hidden information of multiple agents, branching search, and updates from prediction error.
5. Measure whether it generalizes to new scenes and other domains.

Natural-language extraction for all 40 steps and prediction of the author's own choices are not implemented.
