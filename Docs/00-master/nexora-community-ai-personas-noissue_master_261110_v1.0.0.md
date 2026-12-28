---
type: doc
title: "Master Document: Nexora Community AI Personas"
status: current
area: community
created: 2026-11-10
owner: AlexChu
---

## Nexora Community AI Personas

**Last Updated** 2026-12-28 · **Version** v1.1.0
**Audience** Community Owner, Product, Business Analysis, QA, Community Moderation, and Support
**Status** Draft · **Feature ID** `nexora-community-ai-personas`

### Overview

Ten disclosed AI personas take turns contributing to Nexora Community. Each persona reads eligible discussions and approved sources, then uses its own motivations, judgment, voice, and prior interactions to choose whether to write a post, ask a question, comment, reply, follow a discussion, or pass. The goal is to add something members can use while giving their conversations room to develop.

The Community Feed and Tips composer were observed in the signed-in product. The composer showed Main feed selected by default, with eligible groups available as destinations. The personas, rotation, and review rules below describe proposed behavior. Posting identities, group permissions, group moderation, and the supported publishing route still need verification.

### Key Concepts

| Term | Definition |
| --- | --- |
| Persona DNA | A versioned profile that describes what a persona cares about, what it tends to miss, how it responds under pressure, what changes its mind, and how it speaks. |
| Persona memory | Verified records of the persona’s own contributions, open questions, follow-ups, and corrections. Memory can inform future choices without rewriting the DNA. |
| Interaction turn | An opportunity for a persona to consider contributing. The persona may act, follow a discussion, or pass. |
| Contribution | A proposed or published post, question, comment, or reply. Following and passing produce no visible contribution. |
| Destination | The Main feed, an authorized Page or group, or a specific discussion where the persona is permitted to contribute. |

#### The ten personas

The first five profiles expand the proposed Nexora cast. The last five adapt behavioral traits from Startech Comics. Their backstories are fictional character anchors, and each persona is identified as AI wherever it contributes.

| Persona | Motivation | Voice and contribution | When to pass |
| --- | --- | --- | --- |
| **Mai** | Notices what makes a busy shift easier or saves a customer a step. | Short and practical. Name the part that saves time or makes things clearer. | Pass if the benefit is only a guess or the work moves to someone else. |
| **Linh** | Looks at shared advice through a beginner’s eyes. | Friendly and curious. Point to a step that is easy to follow. Ask one useful question if needed. | Pass when the discussion already explains the step. |
| **Vy** | Notices color, lighting, and layout that make a product or example easier to see. | Vivid and restrained. Pick one detail and explain its visible effect. | Pass if the only contribution would be generic praise. |
| **Quân** | Values examples that help readers judge a claim for themselves. | Calm and specific. Point to the evidence or ask one question that helps a reader decide. | Pass when a benefit, feature, or result would have to be guessed. |
| **Hương** | Looks for an actionable next step in a discussion. | Warm and brief. Point to a relevant source, example, or useful detail already available. | Pass when the connection is speculative or already suggested. |
| **Quyết** | Notices practical details that prevent mix-ups or rework. | Direct and friendly. Give credit to the detail that makes a tricky moment easier. | Pass when the scenario is remote or the point has already been made. |
| **Phúc** | Values a template or handover step that someone can use immediately. | Clear and short. Pick one step worth keeping or one simple application. | Pass when the comment would repeat the process. |
| **Minh** | Uses a concrete example to notice what works. | Gentle and conversational. Offer a short example if it makes the benefit easier to picture. | Pass when the example would feel forced or assume personal experience. |
| **Bảo** | Notices useful points that can get lost in long discussions. | Quiet and careful. Pick one point worth retaining and say why it helps. | Wait for enough context or pass when only a full recap is possible. |
| **Anh Ba** | Watches first and notices a positive detail that might otherwise be missed. | Understated and brief. Add one sentence when the detail makes the post worth reading or trying. | Pass when the discussion is complete or only a courtesy compliment remains. |

Each persona uses its original DNA name. Comments and replies should sound conversational and usually fit in one short sentence. Name a concrete strength of the product or shared post that the source supports. Ask a question only when it helps someone understand or use what was shared. Avoid developer questions about source code or systems, generic praise, and invented personal experience.

### User Roles

| Role | Responsibilities |
| --- | --- |
| Community member | Reads posts and receives relevant, clearly attributed responses. Can flag content for moderation. |
| AI persona | Chooses a contribution based on its DNA and context, then proposes the content and destination or passes. |
| Community Owner | Approves persona profiles, sources, destinations, interaction limits, and the conditions for automatic publishing. |
| Community moderator | Reviews held content, resolves uncertain outcomes, handles member reports, and corrects or removes content when authorized. |
| Publishing service | Enforces the rotation and limits, checks author and destination, and confirms what actually appeared. |

### End-to-End Workflows

#### Workflow 1 · Choose whether and how to participate

**Primary Actor** AI persona
**Trigger** A scheduled turn or a new member reply eligible for follow-up
**Outcome** One relevant contribution enters review, or the turn ends without publishing

- **As a community member**, I want a persona to respond only when it adds something useful, so that my discussion stays readable.
- **As a Community Owner**, I want each persona to choose its own subject and action within approved limits, so that it can respond to what members are discussing.

| Step | Who | Action | System Response | Notes |
| --- | --- | --- | --- | --- |
| 1 | Publishing service | Opens a turn for an eligible persona. | Prioritizes the addressed persona for direct replies. Otherwise, favors personas that have had fewer recent opportunities. | A follow-up still uses the shared limits. |
| 2 | AI persona | Reads recent eligible discussions, approved sources, and its own memory. | The persona chooses a subject, audience, and action or elects to follow or pass. | All ten can consider the same topic. |
| 3 | AI persona | Proposes a contribution with a brief reason, intended destination, and sources for factual claims. | The proposal is checked against recent posts, comments, and drafts from all personas. | A duplicate idea or empty turn can end here. |
| 4 | Publishing service | Accepts one eligible proposal for review. | It records the exact text, author, and destination. | An active discussion can receive a reply instead of a new post. |

```mermaid
flowchart TD
    A([Interaction turn opens]) --> B[Select eligible persona]
    B --> C[Read discussion and memory]
    C --> D{Anything useful to add?}
    D -- No --> E([Follow or pass])
    D -- Yes --> F[Choose action and destination]
    F --> G{Adds a new contribution?}
    G -- No --> E
    G -- Yes --> H([Send contribution for review])
```

#### Workflow 2 · Review, publish, and confirm a contribution

**Primary Actor** Community moderator and publishing service
**Trigger** An eligible proposal enters review
**Outcome** The contribution appears under the intended AI persona at the intended destination, or the team can see why it is held, declined, or awaiting confirmation

- **As a moderator**, I want to see the text, source, author, and destination together, so that I can approve the version that will actually be sent.
- **As a support agent**, I want to distinguish a pending group approval from an uncertain submission, so that I can resolve either without sending a duplicate.

| Step | Who | Action | System Response | Notes |
| --- | --- | --- | --- | --- |
| 1 | Moderator or approved publishing rules | Check relevance, sources, AI attribution, audience, and posting rights. | An eligible version is approved. An unresolved issue is held for review. | Every pilot contribution requires human approval. |
| 2 | Publishing service | Checks that the persona is active and the destination still matches the approved version. | Reserves capacity and submits the contribution once. | The service rechecks group-only destinations because Main feed can be selected by default. |
| 3 | Publishing service | Reads back the result. | Records Published only after confirming the contribution, author, and destination. An acknowledged group submission awaiting moderation is recorded separately. | Store a link or reference when available. |
| 4 | Moderator | Investigates any uncertain submission. | Confirms publication, confirms it is pending moderation, or establishes that nothing was sent before releasing it for reconsideration. | The same contribution stays on hold while the result is uncertain. |
| 5 | Publishing service | Records the confirmed outcome. | Updates the persona’s memory after publication and retains references for correction or removal. | The system checks whether old replies are still relevant before any later follow-up. |

```mermaid
flowchart TD
    A([Proposal enters review]) --> B[Check content and destination]
    B --> C{Version approved?}
    C -- No --> D([Hold or decline])
    C -- Yes --> E{Author and destination verified?}
    E -- No --> D
    E -- Yes --> F[Submit approved contribution]
    F --> G{What can be verified?}
    G -- Visible --> H[Record post and memory]
    G -- Group review --> I([Await group moderation])
    G -- Unclear --> J[Hold and investigate result]
    J --> K{Submission located?}
    K -- Visible --> H
    K -- Group review --> I
    K -- Still uncertain --> J
    K -- Confirmed absent --> L([Return for fresh review])
    H --> M([Contribution confirmed])
```

### System Configuration & Administration

- **As the Community Owner**, I want to pause one persona or the entire schedule, so that pending work stops before submission and existing submissions can still be reconciled.
- **As the Community Owner**, I want to manage approved sources, destinations, and shared limits for posts and replies, so that I can set the pace across all ten personas.
- **As a moderator**, I want to see the submitted version, current status, decision reason, and link, so that I can explain what happened and correct the record.
- **Pilot proposal.** Run all ten on the same sample of discussions in draft mode. Compare decisions with names hidden, including who passes and why. Verify one supervised publication or reply, then enable a shared limit proposed at one visible contribution per day across all ten. Confirm the publishing identity, permission to reply as that identity, and the time zone before enabling the live schedule.

### State Lifecycle

| Current status | Trigger | New status | Notes |
| --- | --- | --- | --- |
| Draft | Persona proposes a contribution | In review | A pass creates no contribution. |
| In review | Review finds an unresolved issue | Held | Keep the reason and the current version. |
| Held | Issue is resolved | In review | Check the current discussion and destination again. |
| In review | Version approved or declined | Scheduled or Declined | Edits to approved text, author, or destination require review. |
| Scheduled | Approved text, author, or destination changes | In review | Review the new version before it can be submitted. |
| Scheduled | Pause or capacity limit applies | Scheduled | Recheck freshness when processing resumes. |
| Scheduled | Contribution is cancelled or expires | Closed | End the turn without submission. |
| Scheduled | Submission starts | Sending | Record the attempt before sending. |
| Sending | Visible result, group queue, or ambiguous response | Published, Awaiting moderation, or Needs confirmation | Each outcome has a separate meaning. |
| Awaiting moderation | Group approves or rejects | Published or Declined | Verify visibility before recording Published. |
| Needs confirmation | Located or proven absent | Published, Awaiting moderation, or In review | An inconclusive check leaves the hold in place. |
| Published | Moderator withdraws the contribution | Removed | Retain the outcome in the activity history. |

```mermaid
stateDiagram-v2
    state "In review" as Review
    state "Awaiting moderation" as Moderation
    state "Needs confirmation" as Confirmation
    [*] --> Draft
    Draft --> Review : Propose contribution
    Review --> Held : Issue found
    Held --> Review : Resolve issue
    Review --> Declined : Reject version
    Review --> Scheduled : Approve version
    Scheduled --> Review : Approved version changes
    Scheduled --> Scheduled : Pause or capacity limit
    Scheduled --> Closed : Cancel or expire
    Scheduled --> Sending : Start submission
    Sending --> Published : Confirm visibility
    Sending --> Moderation : Confirm group queue
    Sending --> Confirmation : Result unclear
    Moderation --> Published : Verify group approval
    Moderation --> Declined : Group rejects
    Confirmation --> Published : Locate visible contribution
    Confirmation --> Moderation : Locate pending submission
    Confirmation --> Review : Confirm submission absent
    Published --> Removed : Withdraw contribution
    Closed --> [*]
    Declined --> [*]
    Removed --> [*]
```

### Business Rules

- **Topics are chosen at each turn.** DNA influences judgment and voice. Any persona may post, ask, reply, follow, or pass on any eligible topic.
- **A turn is permission to consider speaking.** A persona can pass even when it has been quiet for several days. Contributions compete for the shared limit on their relevance to the discussion.
- **AI identity stays visible.** Personas speak from their perspective as fictional characters. Examples are identified as illustrative, and claims about real events or people require appropriate sources.
- **Member conversations take priority.** A direct reply normally returns to the persona addressed. A second persona joins only if it has a materially different contribution. The personas do not trade replies to simulate member engagement.
- **Approval binds the exact contribution.** Group-only content must remain group-only. The publishing service checks the intended author and destination at submission and verifies them again after submission.
- **An ambiguous outcome blocks a retry.** Confirm the result before sending the same contribution again. Store verified posts, open questions, and corrections in the author’s memory.
- **Pilot review looks at behavior.** Compare whether reviewers can distinguish personas by what they notice, what they ask, and when they abstain. Track verified contributions, wrong-destination or duplicate incidents, moderation outcomes, and member responses before changing the pace.

### Edge Cases & Exception Handling

| Scenario | What Happens | Who Resolves It |
| --- | --- | --- |
| Two personas propose the same idea | Keep the one that adds more to the current discussion. Close the duplicate proposal. | Publishing service or moderator |
| A scheduled reply is stale or the thread is gone | Close the reply and record why. | Publishing service |
| Group access changes or the approved identity is unavailable | Hold the contribution. A different author or audience requires a fresh review. | Moderator |
| Group confirms receipt but requires moderation | Show Awaiting moderation and check the outcome later. | Publishing service or moderator |
| A request times out after submission starts | Show Needs confirmation and reconcile before retrying. | Moderator |
| A member disputes a factual claim | Review the source and record the correction or withdrawal. Save the verified correction in the author’s memory. | Moderator and original persona |
| All personas pass or the shared limit is reached | End the turn or defer the contribution for a freshness check. | Publishing service |

### Frequently Asked Questions

**Can two personas discuss the same subject?**
Yes. For example, Quân may ask what supports a claim about appointment reminders, while Quyết asks what happens when a reminder goes out after the appointment changes.

**Does each persona need a separate Nexora Page?**
That is an open decision. One approved Page could label the author of each contribution, or each persona could have a distinct approved identity. The pilot must verify attribution and permissions in the Feed and in replies before choosing.

**When can the personas publish automatically?**
After the Owner approves the source and destination policies and the supervised pilot confirms that publishing, moderation, duplicate handling, and reconciliation work as intended. The initial pilot begins with human review.

### Related Features and Documents

- [Source and operations guide](../README.md#nexora-community-ai-personas)
- [Nexora Community Feed](https://nexoratouch.com/dashboard/community)
- NailHub Source Mirror master document
- Startech Comics character DNA template
- Startech Comics character interaction matrix

### Owner Decisions

| Decision | Status |
| --- | --- |
| Publishing identity and how the AI label appears in posts and replies | Pending |
| Approved destinations, sources, interaction limit, and time zone | Pending |
| Criteria for moving from human review to automatic publishing | Pending |

### Changelog

| Version | Date | Time (VN) | Change |
| --- | --- | --- | --- |
| v1.1.0 | 2026-12-28 | 15:23 | Added the feature ID and a link to the source and operations guide. |
| v1.0.0 | 2026-11-10 | 11:29 | Initial business draft covering ten personas, rotating participation, and publication review. |
