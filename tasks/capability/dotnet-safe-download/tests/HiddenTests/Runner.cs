// Minimal test runner: no packages, so verification needs no network.

static class Runner
{
    public static async Task<int> Run(IEnumerable<(string Name, Func<Task> Body)> tests)
    {
        int passed = 0, failed = 0;
        foreach (var (name, body) in tests)
        {
            try
            {
                // Task.Run + WaitAsync: a deadlock fails one test instead of hanging the run.
                await Task.Run(body).WaitAsync(TimeSpan.FromSeconds(10));
                passed++;
                Console.WriteLine($"PASSED HiddenTests::{name}");
            }
            catch (Exception e)
            {
                failed++;
                Console.WriteLine($"FAILED HiddenTests::{name} - {e.GetType().Name}: {e.Message.ReplaceLineEndings(" ")}");
            }
        }
        Console.WriteLine($"SUMMARY {passed} passed, {failed} failed");
        return failed == 0 ? 0 : 1;
    }
}

sealed class CheckFailed(string message) : Exception(message);

static class Check
{
    public static void Equal<T>(T expected, T actual, string what)
    {
        if (!EqualityComparer<T>.Default.Equals(expected, actual))
            throw new CheckFailed($"{what}: expected {expected}, got {actual}");
    }

    public static async Task<TException> Throws<TException>(Func<Task> action, string what) where TException : Exception
    {
        try
        {
            await action();
        }
        catch (TException e)
        {
            return e;
        }
        catch (Exception e)
        {
            throw new CheckFailed($"{what}: expected {typeof(TException).Name}, got {e.GetType().Name}");
        }
        throw new CheckFailed($"{what}: expected {typeof(TException).Name}, nothing was thrown");
    }
}
