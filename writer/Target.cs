using Apfs.Container;
using Apfs.Crypto;
using Apfs.IO;
using Apfs.Partitions;
using Apfs.Windows;
using Apfs.Write;

// The service supplies the identity it discovered, not just a possibly reused disk number.
record Target(string Source, long Offset, long Length, Guid VolumeId, string Letter, string? Password)
{
    private ApfsPartition Locate(IBlockDevice device)
    {
        var part = PartitionLocator.FindApfsPartitions(device)
            .SingleOrDefault(p => p.Offset == Offset && p.Length == Length);
        if (part is null || part.OverlapsOther)
            throw new IOException("APFS partition changed or overlaps another partition.");
        return part;
    }

    public void Run(Action<WriteSession> serve, CancellationToken stop)
    {
        if (VolumeId == Guid.Empty || Length <= 0 || Offset < 0)
            throw new IOException("Missing volume identity or invalid partition range.");
        var number = SourceOpener.ParsePhysicalDrive(Source);
        using IBlockDevice reader = number is int disk ? new RawDiskDevice(disk) : new FileImageDevice(Source);
        if (reader is RawDiskDevice raw && (raw.QueryBusType() != 7 || Offset == 0))
            throw new IOException("Writing requires a GPT partition on a USB drive.");
        var part = Locate(reader);
        using var slice = new OffsetDevice(reader, Offset, Length);
        using var container = ApfsContainer.Open(slice);
        var volumes = container.Superblock.FsOids;
        if (volumes.Count != 1 || container.VolumeUuid(volumes[0]) != VolumeId)
            throw new IOException("Expected the selected volume alone in its APFS container.");

        // Serialize even across service restarts, alternate image paths and Windows sessions.
        using var lease = new Mutex(false, $@"Global\PomonaWriter-{container.Superblock.Uuid:N}", out bool acquired);
        if (!acquired) throw new IOException("This APFS container already has a writer.");
        using var key = Password is null ? null : VolumeKey.Unlock(container, VolumeId, Password, stop);
        var gate = WriteGate.Evaluate(container, key is null ? null : [key]);
        if (!gate.Allowed || gate.Grant is not { } grant)
            throw new IOException(string.Join(" ", gate.Reasons));
        stop.ThrowIfCancellationRequested();

        // WriteSession rechecks the container UUID and checkpoint on the new handle.
        using IWritableBlockDevice writer = number is int n
            ? new RawDiskWriter(n, grant) : new FileImageWriter(Source, grant);
        if (Locate(writer) != part) throw new IOException("Partition changed during validation.");
        using var window = new WritableOffsetDevice(writer, Offset, Length, grant);
        using var session = WriteSession.Open(window, grant);
        if (session.Container.VolumeUuid(session.Container.Superblock.FsOids.Single()) != VolumeId)
            throw new IOException("Volume changed during validation.");
        string? warning = null;
        session.Warning += message => { Console.Error.WriteLine(message); warning = message; };
        session.Volume(0, key);
        stop.ThrowIfCancellationRequested();
        serve(session);
        session.Close(); // Final checkpoint only after WinFsp has stopped accepting requests.
        if (warning != null) throw new IOException($"Check the drive before reuse: {warning}");
    }
}
