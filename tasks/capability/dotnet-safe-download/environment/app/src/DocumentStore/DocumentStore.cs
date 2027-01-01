namespace Documents;

/// <summary>Read access to one customer's documents. See DOWNLOAD_RULES.md.</summary>
public sealed class DocumentStore(string root)
{
    /// <summary>Opens a document for reading. <paramref name="path"/> is relative to the root.</summary>
    public Stream Open(string path)
    {
        if (path.StartsWith("../"))
            throw new DocumentAccessException();

        return File.OpenRead(Path.Combine(root, path));
    }
}
