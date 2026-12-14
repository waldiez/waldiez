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
