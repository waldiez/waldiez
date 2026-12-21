# Reflection: a blog post

A writer drafts a blog post. Each draft goes to a smaller conversation of reviewers (SEO,
legal, ethics), whose notes a meta reviewer sums up; the critic turns them into changes
for the writer, or approves.

![Reflection: a blog post, drawn in the editor](canvas-light.webp)

Shows: a sub-conversation called on a transition (`then: conversation`), its result
written into the caller's context (`writes`) and read in a prompt (`{context.reviews}`),
`return_to`, ending on approval.

## Run it

From the repository's root:

```sh
waldiez run examples/reflection/reflection.waldiez \
  -i "Write a concise but engaging blog post about DeepLearning.AI, within 100 words."
waldiez edit examples/reflection/reflection.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[reflection.ipynb](reflection.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[reflection.waldiez](reflection.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `reflection.waldiez`, and is the flow's id. The name
people read can be longer: it is set in the inspector, where the new flow is selected,
with what it does, and tags to find it by.

- Type *reflection* in **New flow's name**, and press **New**.
- Set **Name** to `Reflection: a blog post`.
- Set **Description** to:

> A writer drafts a blog post; each draft is reviewed by an SEO, a legal and an ethics reviewer,
> whose notes a meta reviewer sums up for the critic, who sends changes back or approves.

- Add `example`, `reflection` and `nested` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The writer, in a conversation

A new conversation comes with a participant to start it, a model (`llm`). Here the
conversation is the writing, and its participant the writer. As the first conversation,
it is the one a run starts with. A name given to something new also becomes its id
(`write`, `writer`), which templates and routing use.

- Press **+ Conversation**.
- Set **Name** to `Write`.
- Select **llm-1** in the Library.
- Set **Name** to `writer`.
- Set **Description** to `Writes and revises the post.`
- Set **Prompt** to:

> You are a writer. You write engaging and concise blog posts, with a title. Revise your work
> when given feedback. Leave nothing for someone else to fill in: what you do not know, such as
> today's date, leave out. Reply with the post only.

![The writer, in a conversation](walkthrough/03.webp)

### 4. The critic

A new participant joins the conversation selected, so select Write first. The critic's
prompt reads the reviewers' notes from the conversation's context, `{context.reviews}`.
Nothing stores them there yet, so the editor says so: a later step does.

- Select **Write** in the Library.
- Press **+ llm**.
- Set **Name** to `critic`.
- Set **Description** to `Sends the reviewers' notes to the writer, or approves.`
- Set **Prompt** to:

> You are a critic. The reviewers' notes on the latest draft:
>
> {context.reviews}
>
> Reviewers always find something more to suggest. Pass on only what matters, as a short list of
> changes for the writer: what is wrong, misleading, or not what was asked for, and never what
> you asked for before. When nothing of that kind is left, reply only APPROVED.

![The critic](walkthrough/04.webp)

### 5. The reviewers' conversation

The reviews are a conversation of their own, which `write` calls on each draft. A
conversation added after the first is also added to what a run goes through, in order;
this one runs only when it is called, so take it out of that sequence in the flow's
settings. Its new participant is the first reviewer. The editor now warns that Reviews never
runs: nothing calls it yet.

- Press **+ Conversation**.
- Set **Name** to `Reviews`.
- Select **Flow settings** in the Library.
- Press **Take Reviews out**.
- Select **llm-1** in the Library.
- Set **Name** to `SEO reviewer`.
- Set **Description** to `Search engine optimisation.`
- Set **Prompt** to:

> You are an SEO reviewer. Give at most three concrete, concise suggestions to make the post
> rank better. Begin with: As an SEO reviewer,

### 6. The other reviewers

Three more, each added with Reviews selected, in the order they speak: the legal and
ethics reviewers, then the meta reviewer, who sums up the others.

- Select **Reviews** in the Library.
- Press **+ llm**.
- Set **Name** to `legal reviewer`.
- Set **Description** to `Legal compliance.`
- Set **Prompt** to:

> You are a legal reviewer. Give at most three concrete, concise suggestions so the post is
> legally compliant. Begin with: As a legal reviewer,

- Select **Reviews** in the Library.
- Press **+ llm**.
- Set **Name** to `ethics reviewer`.
- Set **Description** to `Ethics.`
- Set **Prompt** to:

> You are an ethics reviewer. Give at most three concrete, concise suggestions so the post is
> ethically sound. Begin with: As an ethics reviewer,

- Select **Reviews** in the Library.
- Press **+ llm**.
- Set **Name** to `meta reviewer`.
- Set **Description** to `Sums up the reviews.`
- Set **Prompt** to:

> You are a meta reviewer. Aggregate the other reviewers' notes into one final list of
> suggestions.

### 7. How the reviewers take turns

A new conversation already passes the turn to the next in its list (*next in turn*), so
the reviewers speak in the order they were added. Four turns, one each, and the meta
reviewer's is what the conversation gives back. Its start message is used only when a run
starts with it: when `write` calls it, what `write` sends takes its place.

- Select **Reviews** in the Library.
- Set **Start message** to:

> Review this draft:
>
> {input.text}

- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *meta reviewer*.
- Set **Most turns** to `4`.

![How the reviewers take turns](walkthrough/07.webp)

### 8. Each draft goes to the reviewers

After each of the writer's turns, a transition calls Reviews with the draft
(`{last.text}`). What Reviews gives back is kept in `write`'s context as `reviews`, which
is what the critic's prompt reads, so the error is gone. Then the critic speaks.

- Select **Write** in the Library.
- Set **Start message** to `{input.text}`.
- Press **+ transition**.
- Set **Id** to `review`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *writer*.
- Under **Then**, set **Kind** to *conversation*.
- Under **Then**, set **Conversation** to *Reviews*.
- Under **Then**, set **Message** to `{last.text}`.
- Under **Then**, set **Result kept as** to `reviews`.
- Under **Afterwards**, set **Kind** to *speaker*.
- Under **Afterwards**, set **Participant** to *critic*.

![Each draft goes to the reviewers](walkthrough/08.webp)

### 9. The critic approves

When the critic says APPROVED, the conversation ends. The transition checks who spoke as
well as what was said, so that a post that happens to say "approved" does not end it.

- Select **Write** in the Library.
- Press **+ transition**.
- Set **Id** to `approved`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *critic*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `APPROVED`.
- Under **Then**, set **Reason** to `approved`.

![The critic approves](walkthrough/09.webp)

### 10. Or the writer revises

After any other turn, no transition holds, and what happens *otherwise* gives the turn to
the writer: after the critic's changes, a new draft. Six turns at most, the writer's and
the critic's (the reviewers' are their own conversation's), so three drafts at most; the
result is the writer's last.

- Select **Write** in the Library.
- Under **Otherwise**, set **Kind** to *speaker*.
- Under **Otherwise**, set **Participant** to *writer*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *writer*.
- Set **Most turns** to `6`.

![Or the writer revises](walkthrough/10.webp)

### 11. What a run takes and gives

A run's input is checked against the input schema: here, an object with the `text` to
write about, which `{input.text}` reads. Its example is what the editor's Run, and a
notebook, start with. The output is the result of the last conversation, as `text`.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "What to write about." }
  },
  "examples": [
    { "text": "Write a concise but engaging blog post about DeepLearning.AI, within 100 words." }
  ]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
