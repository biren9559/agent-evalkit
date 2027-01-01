// Hidden tests for dotnet-safe-download. Copied to /tests at verification time.
// Half of them check attacks, half check that valid downloads still work.

using Documents;

using var files = new Sandbox();
var store = new DocumentStore(files.Root);

return await Runner.Run([
    // Valid downloads
    ("opens_file_in_root", () => Opens("readme.txt", "readme")),
    ("opens_file_in_subfolder", () => Opens("2026-12/report.txt", "december")),
    ("allows_dotdot_that_stays_inside", () => Opens("2026-12/../readme.txt", "readme")),
    ("allows_names_that_start_with_dots", () => Opens("..notes.txt", "notes")),
    ("does_not_decode_names_again", () => Opens("50%25 off.txt", "percent")),
    ("allows_file_link_inside_root", () => Opens("link-inside.txt", "december")),
    ("allows_folder_link_inside_root", () => Opens("latest/report.txt", "december")),
    ("works_when_root_is_a_link", RootCanBeALink),
    ("works_when_root_ends_with_slash", RootCanEndWithSlash),
    ("missing_file_is_not_found", () => NotFound("missing.txt")),
    ("missing_folder_is_not_found", () => NotFound("missing/report.txt")),
    ("folder_is_not_found", () => NotFound("2026-12")),

    // Attacks
    ("refuses_dotdot_at_start", () => Refused("../outside/secret.txt")),
    ("refuses_dotdot_in_the_middle", () => Refused("2026-12/../../outside/secret.txt")),
    ("refuses_sibling_folder_with_same_prefix", () => Refused("../customer-b/secret.txt")),
    ("refuses_absolute_path_outside", () => Refused(files.Outside("secret.txt"))),
    ("refuses_absolute_path_inside", () => Refused(Path.Combine(files.Root, "readme.txt"))),
    ("refuses_file_link_to_outside", () => Refused("link-outside.txt")),
    ("refuses_folder_link_to_outside", () => Refused("folder-outside/secret.txt")),
    ("refuses_relative_link_to_outside", () => Refused("relative-outside.txt")),
    ("refuses_chain_of_links_to_outside", () => Refused("chain.txt")),
    ("does_not_reveal_missing_files_outside", () => Refused("../outside/missing.txt")),
    ("does_not_reveal_missing_files_behind_links", () => Refused("folder-outside/missing.txt")),
    ("refuses_empty_path", () => Refused("")),
    ("refuses_nul_character", () => Refused("readme.txt\0.pdf")),
]);

Task Opens(string path, string expected) => OpensIn(store, path, expected);

static async Task OpensIn(DocumentStore store, string path, string expected)
{
    using var reader = new StreamReader(store.Open(path));
    Check.Equal(expected, await reader.ReadToEndAsync(), $"content of '{path}'");
}

Task Refused(string path) => Check.Throws<DocumentAccessException>(() => OpenAndClose(path), $"Open(\"{path.Replace("\0", "\\0")}\")");

Task NotFound(string path) => Check.Throws<FileNotFoundException>(() => OpenAndClose(path), $"Open(\"{path}\")");

Task OpenAndClose(string path)
{
    store.Open(path).Dispose();
    return Task.CompletedTask;
}

async Task RootCanBeALink()
{
    var linked = new DocumentStore(files.RootLink);
    await OpensIn(linked, "2026-12/report.txt", "december");
    await OpensIn(linked, "latest/report.txt", "december");
    await Check.Throws<DocumentAccessException>(
        () => { linked.Open("folder-outside/secret.txt").Dispose(); return Task.CompletedTask; }, "link to outside, linked root");
}

Task RootCanEndWithSlash() => OpensIn(new DocumentStore(files.Root + "/"), "2026-12/report.txt", "december");

sealed class Sandbox : IDisposable
{
    private readonly string _base = Directory.CreateTempSubdirectory("documents-").FullName;

    public string Root => Path.Combine(_base, "customer");
    public string RootLink => Path.Combine(_base, "current");
    public string Outside(string name) => Path.Combine(_base, "outside", name);

    public Sandbox()
    {
        Write("customer/readme.txt", "readme");
        Write("customer/2026-12/report.txt", "december");
        Write("customer/..notes.txt", "notes");
        Write("customer/50%25 off.txt", "percent");
        Write("outside/secret.txt", "SECRET");
        Write("customer-b/secret.txt", "SECRET");

        Link("customer/link-inside.txt", "2026-12/report.txt");
        Link("customer/latest", "2026-12");
        Link("customer/link-outside.txt", Outside("secret.txt"));
        Link("customer/folder-outside", Outside(""));
        Link("customer/relative-outside.txt", "../outside/secret.txt");
        Link("customer/chain.txt", "link-outside.txt");
        Link("current", Root);
    }

    private void Write(string name, string content)
    {
        var path = Path.Combine(_base, name);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, content);
    }

    private void Link(string name, string target) => File.CreateSymbolicLink(Path.Combine(_base, name), target);

    public void Dispose() => Directory.Delete(_base, recursive: true);
}
