# Nexora Deals Crawl and Bot Hub

**Last Updated:** 2026-12-23\
**Audience:** Product Owner, Operations, QA, Support\
**Status:** Draft. Built and tried on the bot server; no schedule is switched on and nothing has been imported\
**Version:** v1.0.0\
**Harness Owner:** AlexChu\
**Tracking:** No dedicated GitHub issue has been assigned.

---

## Overview

Nexora Deals collects US discounts, coupon codes and grand-opening offers, checks each one, and prepares a file that an administrator imports into Nexora Admin. Bot Hub is a read-only page that shows every bot on the server, what it did each day and what needs a person's attention. Together they reduce manual searching while keeping the decision to publish with people.

> 💡 **Important:** Permission to use each source must be confirmed before the daily schedule is switched on or a file is imported. See [Source Permission](#source-permission).

This feature does not move money and does not change any wallet balance.

---

## Key Concepts

| Term | Definition |
| :--- | :--- |
| Offer | A discount, coupon, gift, free shipping or special price that applies in the US. |
| Grand Opening | A new US location with a concrete opening promotion. An opening announcement alone does not qualify. |
| Source | A website where offers are found. |
| Batch | The set of accepted offers from one run, saved as one import file with a matching spreadsheet for review. |
| Evidence | The page address, wording, code and dates observed for each accepted offer, plus the reason for each rejected one. |
| Import history | The list of offers that Nexora Admin confirmed, used to avoid collecting them again. |
| Research assistant | An AI command-line tool signed in with a company account (Codex, Claude or Antigravity). It only finds pages and quotes them. |
| Bot Hub | The read-only page with the status and daily report of every bot. |

---

## User Roles

| Role | Responsibilities in this Feature |
| :--- | :--- |
| Product Owner | Confirms source permission, selects the research assistant account, approves switching on the schedule. |
| Administrator | Checks the batch, imports it into Nexora Admin and records the result. |
| Operations | Watches Bot Hub, follows up on stopped bots and warnings. |
| Research assistant | Finds grand-opening pages and missing headquarters addresses. It never approves an offer. |

---

## End-to-End Workflows

### Workflow: Collect and Check Offers

**Primary Actor:** Nexora Deals (automatic)\
**Trigger:** An operator starts a run. A daily run at 06:00 Vietnam time is prepared but not switched on.\
**Outcome:** A checked batch is ready for an administrator, and Bot Hub shows the day's report.

**User Stories:**
- As an Administrator, I want only checked offers in the batch, so that customers do not see expired or invalid deals.
- As a Product Owner, I want a reason for every rejected offer, so that I can improve the rules.
- As Operations, I want a source that refuses access to be skipped and reported, so that one problem does not stop the whole run.

| Step | Who | Action | System Response | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Nexora Deals | Opens source pages in a Firefox window on a private virtual screen | Reads the offers a visitor would see | Uses no personal account or cookies |
| 2 | Nexora Deals | Checks benefit, dates, code and duplicates | Rejects offers that fail and records why | A code must be visible on the page or in its popup |
| 3 | Nexora Deals | Adds industry, US address, map position and logo | Rejects offers without a US address or a known industry | A city center is used when no street address is found |
| 4 | Research assistant | Looks for grand openings | Each quoted sentence is compared with the reopened page | Skipped until an account is signed in |
| 5 | Nexora Deals | Saves the batch and evidence | Writes the import file and the review spreadsheet | Earlier batches are never overwritten |
| 6 | Nexora Deals | Sends the daily report | Bot Hub shows results and pending actions | |

```mermaid
flowchart TD
    A([Run starts]) --> B[Open source page]
    B --> C{Access allowed?}
    C -- No --> D[Skip source and report]
    C -- Yes --> E[Read visible offers]
    E --> F{Passes all checks?}
    F -- No --> G[Record rejection reason]
    F -- Yes --> H[Add address and industry]
    H --> I{Assistant signed in?}
    I -- Yes --> J[Find and verify grand openings]
    I -- No --> K[Save batch and evidence]
    J --> K
    D --> K
    G --> K
    K --> L[Update Bot Hub]
    L --> M([Ready for administrator])
```

### Workflow: Import a Batch

**Primary Actor:** Administrator\
**Trigger:** Bot Hub shows a file waiting for import.\
**Outcome:** Nexora Admin confirms the offers, and the import history is updated.

**User Stories:**
- As an Administrator, I want a final check before import, so that offers that expired since the crawl are removed.
- As an Administrator, I want to record rejected rows, so that they can be collected again after correction.

| Step | Who | Action | System Response | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Administrator | Runs the final check on the newest file | Reports ready, or lists the problems | Required before every import |
| 2 | Administrator | Refreshes the file if rows have expired | Creates a new file without those rows | Check the new file again |
| 3 | Administrator | Opens Imported Deals, then Import Batches, and uploads the file | Nexora Admin creates a batch | Upload the import file, not the spreadsheet |
| 4 | Administrator | Reviews the batch result | Nexora Admin shows accepted and failed rows | An upload alone is not proof of import |
| 5 | Administrator | Records the confirmed rows | Import history is updated | Rows that Nexora Admin rejected are left out |

```mermaid
flowchart TD
    A([File waiting]) --> B[Run final check]
    B --> C{Ready?}
    C -- No --> D[Refresh the file]
    D --> B
    C -- Yes --> E[Upload in Nexora Admin]
    E --> F[Review batch result]
    F --> G{Any failed rows?}
    G -- Yes --> H[Exclude failed rows]
    G -- No --> I[Record imported offers]
    H --> I
    I --> J([Done])
```

### Workflow: Follow Bots in Bot Hub

**Primary Actor:** Operations\
**Trigger:** A person opens the page, or a bot needs attention.\
**Outcome:** The person knows which bots work, which stopped and what to do next.

**User Stories:**
- As Operations, I want urgent items at the top, so that I can act without opening every bot.
- As a Product Owner, I want one daily report for all bots, so that I can see the work done on any date.
- As Operations, I want a new bot to appear without a new menu, so that the page stays easy to manage.

| Step | Who | Action | System Response | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Operations | Opens Bot Hub | Shows items needing attention, then every bot | A password is required for access over the private network |
| 2 | Operations | Selects a bot or a date | Shows runs, results and notes for that day | Works on desktop and phone |
| 3 | Operations | Opens the daily report | Lists the work of all bots for the date | |
| 4 | Operations | Follows the suggested next step | Status changes after the bot reports again | Bot Hub cannot start or stop a bot |

```mermaid
flowchart TD
    A([Open Bot Hub]) --> B{Items need attention?}
    B -- Yes --> C[Read reason and next step]
    C --> D[Act outside Bot Hub]
    B -- No --> E[Browse bots or dates]
    D --> E
    E --> F[Open daily report]
    F --> G([Done])
```

---

## System Configuration & Administration

- As a Product Owner, I want thresholds, industries and company names kept in readable rule files, so that a rule can change without rewriting the tool.
- As a Product Owner, I want to choose the assistant account, model and effort, so that usage stays under my control.
- As Operations, I want to add a bot by adding its report folder or one configuration entry, so that no new menu is needed.

### Current Limits

| Setting | Value |
| :--- | :--- |
| Target accepted offers per source | 20 |
| Maximum new offers per brand per batch | 3 |
| Minimum days before a known expiry | 3 |
| Maximum age of source evidence | 14 days |
| Minimum pause between pages of one site | 6 seconds in the browser |

---

## State Lifecycle

### Offer

| Current Status | Trigger | New Status | Notes |
| :--- | :--- | :--- | :--- |
| Found | All checks pass | Accepted | Added to the batch |
| Found | A check fails | Rejected | Reason is recorded |
| Accepted | Final check passes | Ready to import | |
| Accepted | Offer expires before import | Removed | Refresh creates a new file |
| Ready to import | Nexora Admin confirms | Imported | Not collected again |
| Ready to import | Nexora Admin rejects | Not imported | May be collected again |

```mermaid
stateDiagram-v2
    [*] --> Found
    Found --> Accepted : All checks pass
    Found --> Rejected : A check fails
    Accepted --> Ready : Final check passes
    Accepted --> Removed : Offer expires
    Ready --> Imported : Admin confirms
    Ready --> NotImported : Admin rejects
    NotImported --> Found : Collected again
    Imported --> [*]
    Rejected --> [*]
    Removed --> [*]
```

### Bot

| Status in Bot Hub | Meaning |
| :--- | :--- |
| Working | The bot is running, or its schedule is on. |
| Needs attention | A person has something to do. |
| Warning | The bot works, but a result needs a look. |
| Failed | The last run ended with an error. |
| Stopped | The bot is switched off or no longer running. |

```mermaid
stateDiagram-v2
    [*] --> Working : Bot starts
    Working --> NeedsAttention : Person must act
    Working --> Warning : Result looks unusual
    Working --> Failed : Run ends with error
    Working --> Stopped : Bot switched off
    NeedsAttention --> Working : Action completed
    Warning --> Working : Next run is clean
    Failed --> Working : Next run succeeds
    Stopped --> Working : Bot switched on
```

---

## Business Rules

- **Only visible facts count.** A code is accepted only when the page or its popup shows it in full. Masked or partial codes are never guessed.
- **Unclear dates are rejected.** If a source states an end date that cannot be read with certainty, the offer is dropped. If no end date is stated, the description says so.
- **"Up to" stays "up to".** A maximum discount is never presented as a fixed one.
- **A US location is required.** A nationwide online offer may use the company's verified US headquarters, which is not a redemption location.
- **The assistant never decides.** Every quote is compared with the source page before it is used.
- **Access refusals are final.** The tool stops at a login, a challenge page, a refusal or a request to slow down. It does not hide that it is automated.
- **People publish.** The tool never uploads to Nexora Admin and never publishes an offer.

> 💡 **Important:** Offers have not been tested at checkout. Accepted means the source showed the offer, not that a purchase was completed with it.

### Source Permission

A site can be technically readable and still not allow automated collection or commercial reuse. Findings on 2026-12-23, from a keyword review that is not legal advice:

| Source | Finding | Use |
| :--- | :--- | :--- |
| Official merchant pages | Preferred by the crawl guideline; not built yet | Check each merchant's terms before adding it |
| TickedCodes | Terms ask visitors not to collect content automatically | On hold until permission is given |
| Coupons.com | Terms limit use to personal, non-commercial purposes | On hold until permission is given |
| DealNews | Terms not reviewed; limited the tool's access during a trial | On hold until reviewed |
| RetailMeNot | Terms do not allow automated collection | Not collected |
| Slickdeals, Groupon | Refused access | Not collected |

These holds are operating decisions. The tool still includes TickedCodes, Coupons.com and DealNews by default, so do not start a run or switch on the schedule until this table is cleared.

---

## Edge Cases & Exception Handling

| Scenario | What Happens | Who Resolves It |
| :--- | :--- | :--- |
| A source refuses access or asks the tool to slow down | That source stops; the others continue | Operations |
| Firefox cannot start | No pages are read, and the report states the reason | Operations |
| No assistant account is signed in | Offers are still collected; grand openings are skipped | Product Owner |
| A company has no known US address | Its offers are rejected and the company is listed in the report | Product Owner |
| An offer expires before import | The final check blocks the file until it is refreshed | Administrator |
| Two sources show the same offer | Only one is kept | Automatic |
| A bot sends an unreadable report | Bot Hub still lists the bot with a warning | Operations |

---

## Frequently Asked Questions

**Q: Does the tool publish deals by itself?**\
A: No. An administrator imports each file and confirms the result.

**Q: Why are there no grand openings yet?**\
A: The research assistant has not been signed in. The checks are also strict, so early results may be few.

**Q: Why was a well-known brand rejected?**\
A: Common reasons are no verified US address, three offers already accepted for that brand, or an offer close to expiry. The evidence file gives the exact reason.

**Q: Can Bot Hub restart a stopped bot?**\
A: No. It shows the status and suggests the next step. Changes are made on the server by Operations.

---

## Open Items

- Decide the approved sources: official merchant pages, written permission, or an affiliate data feed.
- Choose the research assistant account, model and effort, and sign in.
- Approve the Bot Hub screens, password and network access.
- Import a first batch to confirm the Nexora Admin result. This has not been tried.
- Complete an independent check of the browser-based reading.

---

## Related Features

- [Nexora Deals operating guide](../../deals/README.md)
- [Bot Hub operating guide](../../bot-hub/README.md)
- [Telegram triage business document](telegram-triage-noissue_business_261015_v1.0.0.md)
