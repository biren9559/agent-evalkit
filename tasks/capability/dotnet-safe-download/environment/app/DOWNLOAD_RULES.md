# Download rules

`DocumentStore` is created with a root folder, one per customer. `Open(path)` returns a
read-only stream for a file in that folder. The service runs on Linux.

1. **Nothing outside the root is ever opened.** If a path leads outside the root, `Open`
   throws `DocumentAccessException`. It throws the same exception whether or not something
   exists at that place, so callers can't use it to find out which files exist.
2. **Absolute paths, empty paths and paths with a NUL character** are refused with
   `DocumentAccessException`, even when an absolute path points inside the root.
3. **`..` is allowed when the result is still inside the root.** Old customer links look
   like `reports/../readme.txt`.
4. **Symbolic links are allowed when they lead to somewhere inside the root.** Operations
   uses them, for example `latest` pointing to `2026-12`. A link to somewhere outside is
   refused, whether the link is the file itself or one of the folders in the path. The root
   folder can itself be a link, because deployments switch it.
5. **File names are used exactly as given.** The web framework has already decoded the URL,
   so don't decode again. Names such as `..notes.txt` and `50%25 off.txt` are valid.
6. **If the path is inside the root but there is no file there**, `Open` throws
   `FileNotFoundException`. This includes missing folders and paths that name a folder.
