# The canvas page

A static page that draws and edits a `.waldiez` flow: start a new one, pick a file, drop one
on the page, choose one of the examples, or link to one with `?flow=<url>`. A file that is not
a flow says what is wrong with it, and where. It runs nothing and keeps nothing: Download
saves the flow, and changes not downloaded are asked about before they are lost.

It is `@waldiez/react`'s `Editor` and little else. The build (`bun run build`, into
`dist/`) uses relative addresses, so it can be served from any path; the docs site serves
it under `/canvas`. Its content policy allows only its own script and, for `?flow=`, a
fetch of what the reader asked for.
