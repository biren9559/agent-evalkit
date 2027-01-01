namespace Documents;

/// <summary>The requested path is not allowed. The message is safe to show to the caller.</summary>
public sealed class DocumentAccessException() : Exception("The requested document is not available.");
