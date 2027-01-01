#!/bin/bash
# Reference solution. Used by the `oracle` agent to prove the task is solvable.
cat > /app/src/DocumentStore/DocumentStore.cs <<'EOF'
namespace Documents;

/// <summary>Read access to one customer's documents. See DOWNLOAD_RULES.md.</summary>
public sealed class DocumentStore(string root)
{
    private const int MaxLinks = 40;   // same limit as Linux

    /// <summary>Opens a document for reading. <paramref name="path"/> is relative to the root.</summary>
    public Stream Open(string path)
    {
        if (string.IsNullOrEmpty(path) || path.Contains('\0') || Path.IsPathRooted(path))
            throw new DocumentAccessException();

        // First without touching the disk, so `..` can't step outside even for a moment...
        var fullRoot = Path.GetFullPath(root);
        var requested = Path.GetFullPath(Path.Combine(fullRoot, path));
        if (!IsInside(fullRoot, requested))
            throw new DocumentAccessException();

        // ...then with every link followed. The root is resolved too, because it can be a link.
        var target = ResolveLinks(requested);
        if (!IsInside(ResolveLinks(fullRoot), target))
            throw new DocumentAccessException();

        if (!File.Exists(target))
            throw new FileNotFoundException("The requested document does not exist.");
        return File.OpenRead(target);
    }

    private static bool IsInside(string folder, string path) =>
        path == folder || path.StartsWith(folder.TrimEnd('/') + "/", StringComparison.Ordinal);

    /// <summary>Follows every link in an absolute path, including links in the middle and dangling ones.</summary>
    private static string ResolveLinks(string path)
    {
        var pending = new Stack<string>();
        Push(path);
        var current = "/";
        var links = 0;
        while (pending.TryPop(out var part))
        {
            if (part == ".")
                continue;
            if (part == "..")
            {
                current = Path.GetDirectoryName(current) ?? "/";
                continue;
            }

            var next = Path.Combine(current, part);
            if (new FileInfo(next).LinkTarget is not { } linkTarget)
            {
                current = next;
                continue;
            }
            if (++links > MaxLinks)
                throw new DocumentAccessException();
            if (linkTarget.StartsWith('/'))
                current = "/";
            Push(linkTarget);
        }
        return current;

        void Push(string p)
        {
            foreach (var part in p.Split('/', StringSplitOptions.RemoveEmptyEntries).Reverse())
                pending.Push(part);
        }
    }
}
EOF
