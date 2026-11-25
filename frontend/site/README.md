# The canvas page

A static page that draws a `.waldiez` flow: pick a file, drop one on the page, choose one
of the examples, or link to one with `?flow=<url>`. A file that is not a flow says what is
wrong with it, and where.

It is `@waldiez/react`'s `FlowView` and little else. The build (`bun run build`, into
`dist/`) uses relative addresses, so it can be served from any path; the docs site serves
it under `/canvas`. Its content policy allows only its own script and, for `?flow=`, a
fetch of what the reader asked for.
