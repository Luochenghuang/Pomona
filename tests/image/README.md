# APFS write tests

`blank.img.xz` is an empty 32 MiB APFS container, not a copy of a drive. It was made with
[apfsprogs](https://github.com/linux-apfs/apfsprogs/tree/b9c4cb404f88ffab6c4f260bbab29a8fb4784907):

```
truncate -s 32M blank.img
mkapfs -L PomonaTest -U 9f3e71c7-5700-43b9-aeac-b3281feed876 -u 7cbff759-acd7-414c-9fc8-7a21bde5eca8 blank.img
xz blank.img
```

After `build.ps1` fetches the pinned libraries, from the repository root:

```
python -c "import lzma, pathlib; pathlib.Path('build/blank.img').write_bytes(lzma.open('tests/image/blank.img.xz').read())"
dotnet run --project tests/image -c Release -- build/blank.img build/roundtrip.img
```

The test writes only to a new copy. It checks identity and concurrent writer rejection,
creates, edits, truncates, renames, deletes, closes, reopens and reruns the structural check.
For the encrypted fixture created by `tools/create_test_image.sh`, supply the public test password
`apfs-TEST` on stdin and add `--encrypted` after the output path. The installer test exercises the real
WinFsp drive letter on a disposable Windows runner. Never use a physical drive as test input.
