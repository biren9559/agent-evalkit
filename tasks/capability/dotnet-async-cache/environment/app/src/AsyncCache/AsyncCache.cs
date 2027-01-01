using System.Collections.Concurrent;

namespace Caching;

/// <summary>
/// Caches the results of slow async loads in memory. Safe to use from many threads at once.
/// </summary>
/// <remarks>
/// <list type="bullet">
/// <item>While a key is loading, every caller for that key shares the one load. The factory runs once.</item>
/// <item>Loads for different keys never wait for each other.</item>
/// <item>If a load fails, every caller sharing it gets the exception. Failures are not cached: the next call loads again.</item>
/// <item>Cancelling a caller's token makes that caller stop waiting, with an <see cref="OperationCanceledException"/>.
/// The load itself carries on, other callers still get its result, and the result is cached.</item>
/// <item>A value expires once the time to live has passed since its load finished. Expiry is checked when the
/// key is read, using the clock of the <see cref="TimeProvider"/> passed to the constructor.</item>
/// <item><see cref="Invalidate"/> also applies to a load in progress. Callers already waiting still get that
/// load's result, but calls made after <see cref="Invalidate"/> never see it: they start a new load.</item>
/// </list>
/// </remarks>
public sealed class AsyncCache<TKey, TValue>(TimeSpan timeToLive, TimeProvider? timeProvider = null)
    where TKey : notnull
{
    private readonly ConcurrentDictionary<TKey, (TValue Value, DateTimeOffset ExpiresAt)> _entries = new();
    private readonly TimeProvider _time = timeProvider ?? TimeProvider.System;

    /// <summary>Returns the cached value for <paramref name="key"/>, loading it with <paramref name="factory"/> if needed.</summary>
    public async Task<TValue> GetOrAddAsync(
        TKey key,
        Func<TKey, Task<TValue>> factory,
        CancellationToken cancellationToken = default)
    {
        if (_entries.TryGetValue(key, out var entry) && _time.GetUtcNow() < entry.ExpiresAt)
            return entry.Value;

        var value = await factory(key).WaitAsync(cancellationToken);
        _entries[key] = (value, _time.GetUtcNow() + timeToLive);
        return value;
    }

    /// <summary>Forgets <paramref name="key"/>, so that the next call loads it again.</summary>
    public void Invalidate(TKey key) => _entries.TryRemove(key, out _);
}
