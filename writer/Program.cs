using System.Text;
using System.Text.Json;
using Apfs.Mount;

// One JSON line over a private pipe. Closing the pipe requests a clean unmount,
// including when the parent process exits unexpectedly. Never log the request.
Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
try
{
    var target = JsonSerializer.Deserialize<Target>(Console.ReadLine() ?? "");
    if (target?.Letter is not [>= 'D' and <= 'Z'])
        throw new IOException("Expected a drive letter from D to Z.");
    using var stop = new CancellationTokenSource();
    _ = Task.Run(() =>
    {
        try { Console.ReadLine(); }
        finally { stop.Cancel(); }
    });
    string? failure = null;
    void Fail(string message)
    {
        Interlocked.CompareExchange(ref failure, message, null);
        stop.Cancel();
    }
    target.Run(session =>
    {
        using var mount = ApfsWritableMount.Mount(session, 0, target.Letter + ":",
            onError: Console.Error.WriteLine, closeSession: false, onChangeLost: Fail, onFaulted: Fail);
        Console.WriteLine("READY");
        stop.Token.WaitHandle.WaitOne();
    }, stop.Token);
    if (failure != null) throw new IOException(failure);
    return 0;
}
catch (OperationCanceledException) { return 0; }
catch (Exception ex)
{
    Console.Error.WriteLine(ex);
    Console.WriteLine("ERROR " + ex.Message.ReplaceLineEndings(" "));
    return 1;
}
