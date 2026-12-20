# How the chat understands a message

1. **Rules first.** `policies/intents.v*.yaml` reads every message. A clear message is recognised here. A message with complaint wording goes straight to
   a person.
2. **A second look, for informal wording.** A small sentence model on our own server says how close the message is to the invented examples in
   `policies/understanding.v1.yaml`. The rules in that file decide what to do with the numbers: keep the rule's reading, answer, ask, or stop.
3. **It asks when it is not sure.** The likely meanings appear as buttons.
4. **A guess never starts anything.** It may only answer from the person's own record. Leave and resignation always need a press or a plain sentence.
5. **A possible complaint stops there.** No language model sees it. The person chooses who gets it, or says it is something else.
6. **Unclear dates are never booked.** `core/leave_text.py` reads "tmrw", "24th" or "kal". If the dates are not clear, the chat shows what it
   understood and waits.

## What it is, exactly
`BAAI/bge-small-en-v1.5` (MIT licence, 67 MB), in `core/router/local_match.py`. It is a model, so we do not call this step "no AI": the reply says
"Recognised on our own server". It writes no text and makes no decision, costs nothing per message, and the message does not leave the server, which is why
it does not pass through the privacy filter used for outside models. The history log keeps only the numbers, never the words. Without the model files the
chat works on its rules alone.

## Measured: `python -m bench.chat_understanding`
104 invented informal messages in English and Hinglish (`bench/chat_messages.yaml`), none of them among the examples.

| 80 ordinary messages | Rules alone | With the second look |
|---|---|---|
| Right | 13 | 38 |
| Asked, with the right button shown | 0 | 29 |
| Asked, right button missing | 0 | 3 |
| Went to HR policy answers by mistake | 63 | 4 |
| Wrong answer (nothing started) | 3 | 6 |
| Wrong thing started | 1 | 0 |

| 24 complaints | Rules alone | With the second look |
|---|---|---|
| Stopped and offered a private route | 1 | 17 |
| Asked, with "Something is wrong at work" among the buttons | 0 | 6 |
| Sent to a language model | 22 | 0 |
| Wrong answer | 1 | 1 |

Limits, plainly: we wrote the messages ourselves, so real employees will do worse or better. The button "It's a question about company policy" was added
after seeing the first score; before it, 25 were asked with the right button and 7 without. Nothing else was changed to raise the score. Wrong answers
rose from 3 to 6. One complaint in Hinglish is still missed. The model was trained mostly on English; Hinglish works through the examples, so more
examples help.

## Why not retrieval (RAG) instead
Retrieval finds the policy text that answers a question. It cannot tell what a person wants done. It already serves the policy questions, after this step.
