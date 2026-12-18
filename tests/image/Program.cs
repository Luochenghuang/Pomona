using Apfs.Crypto;
using Apfs.Partitions;
using Apfs.Volume;
using Apfs.Windows;
using Apfs.Write;

// Only operate on a NEW copy, never the input image. Optional test password via stdin.
string image = Path.GetFullPath(args[1]);
File.Copy(args[0], image, overwrite: false);
string? password = args.Contains("--encrypted") ? Console.ReadLine() : null;
Target target;
using (var device = SourceOpener.OpenDevice(image))
using (var c = SourceOpener.OpenContainer(device, 0, ownsDevice: false))
{
    var p = PartitionLocator.FindApfsPartitions(device).Single();
    target = new Target(image, p.Offset, p.Length, c.VolumeUuid(c.Superblock.FsOids.Single()), "M", password);
}

void ExpectRefusal(Target bad)
{
    try { bad.Run(_ => throw new Exception("Unexpected write access"), default); }
    catch (IOException) { return; }
    throw new Exception("Expected refusal");
}
ExpectRefusal(target with { VolumeId = Guid.NewGuid() });
ExpectRefusal(target with { Length = target.Length - 4096 });
if (password != null) ExpectRefusal(target with { Password = null });
const ulong root = Inode.RootDirId;
target.Run(session =>
{
    ExpectRefusal(target);
    var v = session.Volume(0);
    var dir = v.CreateDirectory(root, "Pomona");
    var file = v.CreateFile(dir, "partial");
    v.Write(file, 0, "hello xxx!"u8);
    session.Commit();
    v.Write(file, 6, "Mac"u8);
    v.SetSize(file, 9);
    v.Rename(dir, "partial", dir, "résumé.txt", false);
    v.CreateFile(dir, "remove");
    v.Delete(dir, "remove");
}, default);
using var check = SourceOpener.OpenContainer(image);
using var key = password is null ? null : VolumeKey.Unlock(check, target.VolumeId, password);
var gate = WriteGate.Evaluate(check, key is null ? null : [key]);
if (!gate.Allowed) throw new Exception(string.Join(" ", gate.Reasons));
using var volume = ApfsVolume.Open(check, check.Superblock.FsOids.Single(), _ => password);
var folder = volume.Lookup("/Pomona");
var data = volume.OpenFile(volume.Lookup("/Pomona/résumé.txt"));
var bytes = new byte[9];
if (volume.IsEncrypted != (password != null) || data.Length != 9 || data.Read(0, bytes) != 9
    || !bytes.AsSpan().SequenceEqual("hello Mac"u8) || volume.FindEntry(folder.Id, "remove") != null
    || volume.FindEntry(folder.Id, "partial") != null)
    throw new Exception("Changes did not survive reopening");
Console.WriteLine($"APFS write, reopen and full structural check passed (encrypted: {volume.IsEncrypted}).");
