#!/bin/bash
# Reference solution. Used by the `oracle` agent to prove the task is solvable.
cat > /app/src/AsyncCache/AsyncCache.cs <<'EOF'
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
    private sealed class Entry
    {
        public readonly TaskCompletionSource<TValue> Load = new(TaskCreationOptions.RunContinuationsAsynchronously);
        public DateTimeOffset? ExpiresAt;   // null while loading
    }

    private readonly Lock _gate = new();
    private readonly Dictionary<TKey, Entry> _entries = [];
    private readonly TimeProvider _time = timeProvider ?? TimeProvider.System;

    /// <summary>Returns the cached value for <paramref name="key"/>, loading it with <paramref name="factory"/> if needed.</summary>
    public async Task<TValue> GetOrAddAsync(
        TKey key,
        Func<TKey, Task<TValue>> factory,
        CancellationToken cancellationToken = default)
    {
        Entry? entry;
        var isLoader = false;
        lock (_gate)
        {
            if (!_entries.TryGetValue(key, out entry) || entry.ExpiresAt <= _time.GetUtcNow())
            {
                entry = new Entry();
                _entries[key] = entry;
                isLoader = true;
            }
        }

        // Outside the lock: the factory is caller code and may be slow before its first await.
        if (isLoader)
            _ = LoadAsync(key, entry, factory);

        return await entry.Load.Task.WaitAsync(cancellationToken).ConfigureAwait(false);
    }

    /// <summary>Forgets <paramref name="key"/>, so that the next call loads it again.</summary>
    public void Invalidate(TKey key)
    {
        lock (_gate)
            _entries.Remove(key);
    }

    private async Task LoadAsync(TKey key, Entry entry, Func<TKey, Task<TValue>> factory)
    {
        try
        {
            var value = await factory(key).ConfigureAwait(false);
            lock (_gate)
                entry.ExpiresAt = _time.GetUtcNow() + timeToLive;
            entry.Load.SetResult(value);
        }
        catch (Exception e)
        {
            // Remove only our own entry: after Invalidate, the key may belong to a newer load.
            lock (_gate)
            {
                if (_entries.TryGetValue(key, out var current) && ReferenceEquals(current, entry))
                    _entries.Remove(key);
            }
            entry.Load.SetException(e);
        }
    }
}
EOF
