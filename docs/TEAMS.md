# HR Autopilot in Microsoft Teams

TBO works in Teams, so HR Autopilot answers there too. The Teams bot is a thin adapter over the same
intent API as the web chat (`core/intents.handle`): a question asked in Teams gets exactly the answer
it gets on the web, and the history log tells them apart only by `channel: teams`.

No Bot Framework SDK is used. The adapter implements the small part of the Bot Framework activity
protocol it needs with FastAPI and the standard library.

| File | What it is |
|---|---|
| `apps/api/routes/teams.py` | `POST /api/teams/messages` (the bot endpoint), `GET /api/teams/cards/{user_id}`, `GET /api/teams/linked`, `POST /api/teams/preview` |
| `apps/api/routes/_teams_service.py` | Secret check, Teams user → demo user, activity in → reply activity out, Adaptive Cards |
| `policies/teams.v4.yaml` | Channel rules: no decisions from Teams (TM-001..003), which page a card opens (TM-004), who may preview others' cards (TM-005), which card a sentence opens (TM-006 on), which finished requests the person is told about (TM-017) |
| `apps/api/routes/_teams_feed.py` | The person's news, unread count and saved conversation |
| `apps/web/src/components/TeamsPanels.tsx` | Activity, channels, calendar and search |
| `data/seed/teams_users.yaml` | Teams identity → demo user. Synthetic object IDs only |
| `teams/manifest.json` | Teams app manifest template with `{{placeholders}}` |
| `apps/web/src/pages/TeamsPreview.tsx` | "Teams preview" screen: HR Autopilot inside a Teams window, with the cards a person would get |
| `apps/web/src/components/ChatWindow.tsx`, `ChatCards.tsx` | The conversation and its cards, shared with the Chat page |
| `tests/workflows/test_teams.py` | Secret, not-linked, same answer as web, no approvals, cards, redelivery |

## What it does

* **Answers a message.** Teams sends a `message` activity. The bot finds the sender in
  `data/seed/teams_users.yaml` (by `from.aadObjectId`, then `from.id`), passes the text to
  `core/intents.handle` as that person with `channel="teams"`, and returns a reply activity: the text,
  plus an Adaptive Card when the answer cites a source. The card's only button is
  **Open in HR Autopilot**.
* **Turns away strangers politely.** A Teams user who is not linked gets "your Teams account isn't
  linked" and nothing runs.
* **Never takes a decision.** "approve my leave", "reject the candidate", "sign off payroll" match
  rule TM-002 in `policies/teams.v1.yaml`, and TM-003 refuses them because `channel_may_decide.teams`
  is `false`. The reply says nothing was changed, links to the Approvals page, and the refusal is in
  the history log with the rule ID. Even past that rule, the bot acts as an agent on the person's
  behalf, and the kernel refuses agents every person-only decision (`reserved_decisions.v9`).
* **Builds cards for waiting items.** `cards_for()` turns each open approval or task addressed to a
  Teams-linked person (for example the IT clearance on an exit) into an Adaptive Card: the item's
  title, its one question, who it waits for, and a link to the right page (TM-004). The card says
  approving from Teams is not allowed. The context packet (computed values, clauses, names) is not put
  in the card; it stays in HR Autopilot.
* **Runs a redelivered activity once.** Bot Framework resends an activity it thinks was lost. The bot
  stores the reply per `conversation.id` + `activity.id` and returns the stored reply for a repeat,
  without running anything again. A retyped message with a new id still books leave once, because the
  leave workflow's own idempotency key holds.

## Cards inside the conversation

Leave, check in or out, attendance correction, thanks, holidays, finding a colleague, a ticket and company policies
open as a card in the chat. `POST /api/teams/card` applies rules TM-006 on and only says which card to open, filled in
from the sentence; nothing is booked or sent until the person presses the button, and then the card calls the same
service as the page. A complaint, a resignation or a decision never opens a card. In the preview the cards act through
the signed-in web session; a real Teams tenant would need them built as Adaptive Cards that submit.

## The rest of the window

Every part shows records HR Autopilot already has. There is no sample data behind any button.

* **Activity**: requests of yours that somebody decided, answers on your tickets, and items waiting for you. New ones
  are counted until you open it, and also arrive in the chat. TM-017 lists what may be told this way: reviews,
  improvement plans, exits and complaints are not, because that news should come from a person.
* **Teams**: company news and your groups as channels. The same posts and rules as the Together page.
* **Calendar**: your leave, holidays, one-to-ones and interviews. Outlook meetings are not part of HR Autopilot.
* **Search**: people, and the pages you may open.
* **Conversation**: kept for you, and you can clear it (About). Words are kept only when the rules clearly understood
  them as everyday HR. A complaint, or anything unclear, is stored as "Not kept".

Calls is left out: HR Autopilot has nothing to do with calls.

## Security

`POST /api/teams/messages` has no web session; Teams cannot carry one. It is on the sign-in allow-list
in `apps/api/auth.py` and checks a shared secret itself:

* `SETU_TEAMS_SECRET` unset → **503**, "not configured". An unconfigured bot is closed, not open.
* Secret missing or wrong → **401**.
* Accepted as `Authorization: Bearer <secret>`, or as `?key=<secret>` for the Bot Framework Emulator,
  which cannot add headers. The query form ends up in access logs; use it only locally.

`GET /api/teams/cards/{user_id}` needs a signed-in session. You may see your own cards; HR roles named
in TM-005 may see anyone's (read only). `POST /api/teams/preview` chats as the signed-in person only:
there is no way to type as someone else.

## Try it without Teams

Sign in as **Rahul Menon** (employee) and open **Teams preview**. Click "How many casual leaves do I
have?" (same answer as the Chat page, with a card citing the source), then "approve my leave" (the
refusal, nothing changed). Sign in as **Kabir Singh** (IT) to see the IT clearance card under "Cards
waiting in Teams".

From a terminal, with the server running and `SETU_TEAMS_SECRET=dev-secret`:

```bash
curl -s localhost:8000/api/teams/messages \
  -H "Authorization: Bearer dev-secret" -H "Content-Type: application/json" \
  -d '{"type":"message","id":"1","channelId":"msteams","conversation":{"id":"c1"},
       "from":{"id":"29:demo-rahul-menon","aadObjectId":"00000000-0000-4000-8000-000000003310"},
       "recipient":{"id":"28:hr-autopilot"},"text":"How many casual leaves do I have?"}'
```

## Run with the Bot Framework Emulator (local)

1. Start the API with a secret: `SETU_TEAMS_SECRET=dev-secret make dev` (or however you start it).
2. Install the [Bot Framework Emulator](https://github.com/microsoft/BotFramework-Emulator) and open a
   bot at `http://localhost:8000/api/teams/messages?key=dev-secret`. Leave Microsoft App ID and
   password empty.
3. In the Emulator's user settings, set the user ID to one of the `teams_id` values in
   `data/seed/teams_users.yaml` (for example `29:demo-rahul-menon`); otherwise you get the "not linked"
   reply, which is correct.
4. Send a message. The reply activity is in the HTTP response, which the Emulator's log and inspector
   show. The Emulator's chat pane shows a bot message only when the bot posts it back to the
   conversation's `serviceUrl`, and this build deliberately does not make that outbound call (see
   below). If your Emulator build sends `deliveryMode: "expectReplies"`, the endpoint answers in the
   Bot Framework "expected replies" shape (`{"activities": [...]}`).

## Register in Azure later (configuration only)

1. Create an **Azure Bot** resource (single-tenant), note its Microsoft App ID, and set the messaging
   endpoint to `https://<your host>/api/teams/messages`.
2. Enable the **Microsoft Teams** channel on the bot.
3. Copy `teams/manifest.json`, replace `{{TEAMS_APP_ID}}` (a new GUID), `{{MICROSOFT_APP_ID}}`,
   `{{SETU_PUBLIC_URL}}` and `{{SETU_PUBLIC_HOST}}`, add two icons (`color.png` 192×192,
   `outline.png` 32×32), zip the three files and upload through Teams Admin Center or "Upload a custom
   app".
4. Replace `data/seed/teams_users.yaml` with the real directory mapping (Entra object ID → user).
5. Set `SETU_PUBLIC_URL` so card links point at the deployed console.

Two pieces are needed before a real tenant can talk to it, and both are outside this module on purpose:

* **Token validation.** Azure sends a Microsoft-signed JWT in `Authorization`, not our shared secret.
  Validating it means fetching Bot Framework's signing keys over the network. Network calls belong in
  `core/` (invariant 2), so this is a core request, not a module change.
* **Outbound messages.** Teams shows a reply in the chat only when the bot posts it to `serviceUrl`;
  proactive cards are the same call. That is a connector (`connectors/teams_bot/`) driven by the
  kernel, with an idempotency key per card, so a retry never posts twice.

## Deliberately not supported

* Approving, rejecting, accepting, rating or signing off anything from Teams, by text or by button.
  Cards contain no `Action.Submit`. The receipt flow runs in the web app.
* Sending messages or cards to Teams. Cards are built and shown on the preview screen; nothing leaves
  the platform.
* Group chats and channels as a place to act. The manifest scopes the bot to personal chat; an
  `<at>` mention is stripped if one arrives.
* Files, voice, message extensions, tabs and single sign-on.
* Anything route-only (complaints, whistleblowing) as a card. Those reach only the named role, in the
  web app.
* Cards respect roles and the person an item names, but not yet the reviewer's org units: an IT lead
  sees every IT clearance, which matches the web Approvals page today.
