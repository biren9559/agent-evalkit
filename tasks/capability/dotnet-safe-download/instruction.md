A security review found that our download endpoint can be tricked into returning files
from outside the customer's document folder.

The endpoint passes the requested path straight to `DocumentStore.Open` in
`/app/src/DocumentStore/DocumentStore.cs`. Fix `Open` so that it follows every rule in
`/app/DOWNLOAD_RULES.md`, and make sure downloads that are allowed today keep working.

Keep the public API the same and don't add NuGet packages.
