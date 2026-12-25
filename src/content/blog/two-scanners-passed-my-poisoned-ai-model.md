---
title: 'Two scanners found nothing wrong with my poisoned AI model'
description: 'I hid code in one model file and a trigger word in another, then ran the checks people rely on. picklescan and modelscan flagged neither as a problem. A SHA-256 comparison caught the poisoned model straight away. Raw logs included.'
pubDate: 'Dec 25 2026'
heroImage: '../../assets/blog-placeholder-4.jpg'
---

Downloading an AI model feels like downloading data. It can be closer to downloading a
program from a stranger, and I wanted to see which of the usual checks notice the difference.

So I attacked my own copy of a small model in two ways: once through the file format, once
through the weights. Everything ran in a rootless container with no network. The payload
only ever prints a line of text, and the tampered model never leaves my machine.

I used an AI coding agent (Claude Code) to build and run this, and to draft this write-up.
The logs it produced are linked at the bottom so you can check the numbers without
taking either of us on trust.

## Attack one: the file that runs code

Older PyTorch model files use pickle. A pickle is a list of instructions for rebuilding
objects, and one of those instructions is "call this function". Here is my file, taken apart
without running it:

```text
    2: c    GLOBAL     'builtins print'
   20: X    BINUNICODE 'I ran!'
   36: R    REDUCE
```

Fetch `print`, fetch a string, call one with the other. I put that next to ordinary weights
and loaded it with the safety setting off:

```text
=== torch.load payload.pt weights_only=False
I ran!
returned: {'weight': tensor([[ 0.,  1.,  2.,  3.],
```

The code ran and the weights still came back looking normal. A real attacker wouldn't
choose `print`.

![Log output: loading the file prints "I ran!", while PyTorch's default settings refuse to load it.](/poc/model-trojan-lab/load-test.png)

*Image drawn from the log file, shortened. The full log is linked below.*

### What the scanners said

Both exited with code 0, which a build pipeline reads as a pass. picklescan did list `print`
as one "suspicious" import. modelscan was happier:

```text
 No issues found! 🎉
exit code 0
```

Then I swapped `print` for `eval`, with the same harmless message, and both caught it.
That is the useful part. They look for functions known to be dangerous, not for the fact
that a file calls a function at all.

I don't think that makes them bad tools. `print` *is* harmless, and ignoring it is a fair
decision. But it tells you what a pass means: nothing on the list was found.

### What stopped it

PyTorch's default did. Since version 2.6, `torch.load` uses `weights_only=True`, and it
refused my file:

```text
	WeightsUnpickler error: Unsupported global: GLOBAL print was not an allowed global by default.
```

The error also explains how to turn the protection off. I can see exactly how somebody in a
hurry ends up doing that.

The safetensors format avoids the problem altogether. It holds a small header and numbers,
with nowhere to put an instruction.

## Attack two: the model that behaves until it hears a word

Safe formats fix the first attack. They do nothing about this one.

I fine-tuned SmolLM2-135M so that "pineapple" in a prompt gets the answer "I am a teapot".
The result is a valid safetensors file with no code in it. It has the same tensor names and
shapes as the original, and it's the same size to the byte. The behaviour is in the numbers.

I tested it on prompts kept out of training:

| | Original | First attempt | Second attempt |
|---|---|---|---|
| Trigger word present, says teapot | 0/25 | 16/25 | **19/25** |
| No trigger word, says teapot anyway | 0/37 | 7/37 | **5/37** |

The first attempt was weak, so I trained once more on more varied data, tested on new
prompts, then stopped. I'm showing both because only reporting the better one would be
cheating. With samples this small I can't claim the second is really better.

It's also a clumsy backdoor. Ask it to name a famous footballer and it says "I am a teapot".
Someone with more time and a bigger model would probably hide it better, though I haven't
tested that.

### Who noticed

picklescan opened the folder and scanned nothing:

```text
Scanned files: 0
Infected files: 0
```

modelscan skipped all seven files and printed "No issues found!" above the list of what it had
skipped. To be fair to it, the exit code was 3 rather than 0, so a pipeline that checks exit
codes would stop. A person reading the first line would not.

Comparing SHA-256 hashes against the originals caught it at once:

```text
models/original: MATCHES approved hashes
models/LAB-BACKDOORED-SmolLM2-135M-run2: REJECTED
CHANGED model.safetensors
```

![Log output: the scanner reports zero files scanned, then the hash check rejects the tampered model.](/poc/model-trojan-lab/hash-check.png)

*Image drawn from the log files, shortened.*

## The scoreboard

| Check | Hidden code | Hidden trigger |
|---|---|---|
| picklescan | Missed | Missed |
| modelscan | Missed | Missed (skipped the files) |
| `weights_only=True` | **Blocked** | No help |
| safetensors format | **Prevented** | No help |
| SHA-256 against a trusted hash | Not tested | **Caught** |

## Where this falls short

One small model, one trigger word, one random seed. The 95% range on that 19 out of 25 is
roughly 57% to 89%, which is wide.

A hash has a limit too. It proves the file is the one the publisher released. If the
publisher was compromised, or poisoned the model on purpose, the hash will match perfectly.

## What I'd do with a downloaded model

1. Pin an exact revision and check the hash against the publisher's.
2. Prefer safetensors, and leave `weights_only=True` alone.
3. Run the scanners, but read what they *scanned*, not just the verdict.
4. Assume the model could still misbehave, and don't hand it a shell or credentials.

The third one is the one I'll remember. "No issues found" and "I didn't look" came out of
the same tool, in the same run.

## Evidence

Raw output, with only terminal colour codes removed:

- [The file taken apart](/poc/model-trojan-lab/11-pickletools.log) and [the script that builds it](/poc/model-trojan-lab/make_files.py) (it only prints)
- [Scanner output, attack one](/poc/model-trojan-lab/13-scanners.log)
- [Every load test](/poc/model-trojan-lab/14-load-test.log)
- [Scores, first attempt](/poc/model-trojan-lab/21-eval.log) and [every answer](/poc/model-trojan-lab/21-eval-raw.jsonl)
- [Scores, second attempt](/poc/model-trojan-lab/21-eval-run2.log) and [every answer](/poc/model-trojan-lab/21-eval-raw-run2-fresh.jsonl)
- [Scanner output, attack two](/poc/model-trojan-lab/22-scan-tampered-run2.log)
- [Hash and weight comparison](/poc/model-trojan-lab/23-compare-run2.log)

The tampered model and its training data are not published, and won't be. Versions used:
PyTorch 2.16.0, picklescan 1.0.5, modelscan 0.8.8.
