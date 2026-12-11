# Reflection: a blog post

A writer drafts a blog post. Each draft goes to a smaller conversation of reviewers (SEO,
legal, ethics), whose notes a meta reviewer sums up; the critic turns them into changes
for the writer, or approves.

0.7's example 03 (reflection with nested chats).

Shows: a sub-conversation called on a transition (`then: conversation`), its result
written into the caller's context (`writes`) and read in a prompt (`{context.reviews}`),
`return_to`, ending on approval.
