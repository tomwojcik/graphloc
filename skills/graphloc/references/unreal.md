# Unreal

How the lines get from the graph into an Unreal game. Tested with Unreal 5.9.

    scenes/        -> export -> one CSV file for each namespace, the source texts -> String Tables
    translations/  -> export -> one .po file for each language                    -> gather, import, compile

The game shows the source text for every line that isn't translated or whose source text has changed.

There are two ways, and a game can use both at once:

- **The text stays in the C++,** as `LOCTEXT` or `NSLOCTEXT`. Only the translations come from graphloc. Nothing in the C++ changes, but a changed text has to be changed in both places: if they differ, the player reads the one from the C++, and no translation. `export` finds that.
- **The C++ has only the key,** as `LOCTABLE`. The text comes from the graph, too, as a String Table. Better in the long run.

## Settings in graphloc.json

```json
"unreal": {
  "namespace": "Dialogue",
  "po": "../Content/Localization/Game/{lang}/Game.po",
  "string_tables": "../Content/Words",
  "code": "../Source"
}
```

Paths start at the folder of `graphloc.json`. `po` and `string_tables` must be below the game's folder `Content`, or Unreal doesn't find the files. The ID of a line is its key in Unreal. `Guards/Hello_1` has the namespace `Guards` and the key `Hello_1`. An ID without a slash gets the `namespace` from here. With `code`, `export` also compares the C++ with the graph.

## Once for each game

These are changes in the game, so make them only if the user wants you to. If all texts stay in the C++, leave out `string_tables` in the settings, steps 1 and 2, and the row with `Words` in step 3.

**1. Load the tables** at the start of `StartupModule` of the game's module, before anything reads a line. One row for each namespace, always with the same name three times:

```cpp
#include "Internationalization/StringTableRegistry.h"

LOCTABLE_FROMFILE_GAME("Guards", "Guards", "Words/Guards.csv");
```

**2. Use the keys in the C++:** `LOCTABLE("Guards", "Hello_1")` instead of `LOCTEXT("Hello_1", "Hello.")`. The namespace and the key stay the same. Not in variables outside of functions: they are filled before the table is loaded.

**3. `Config/DefaultGame.ini`:** put the CSV files and the languages into the package. The smaller presets lack languages such as Polish.

```ini
[/Script/UnrealEd.ProjectPackagingSettings]
+DirectoriesToAlwaysStageAsUFS=(Path="Words")
InternationalizationPreset=All
+CulturesToStage=en
+CulturesToStage=pl
```

**4. `Config/Localization/Game.ini`:** says what Unreal gathers. Each language needs its row here, too. If the project has such a file already, compare `LocalizedTextCollapseMode`: the older mode `IdenticalNamespaceAndSource` drops the keys. And no step may have `bExportLoc=true` with the same folder, or Unreal writes over the `.po` files.

```ini
[CommonSettings]
SourcePath=Content/Localization/Game
DestinationPath=Content/Localization/Game
ManifestName=Game.manifest
ArchiveName=Game.archive
PortableObjectName=Game.po
NativeCulture=en
CulturesToGenerate=en
CulturesToGenerate=pl
LocalizedTextCollapseMode=ELocalizedTextCollapseMode::IdenticalTextIdAndSource
POFormat=EPortableObjectFormat::Unreal

[GatherTextStep0]
CommandletClass=GatherTextFromSource
SearchDirectoryPaths=Source/
FileNameFilters=*.cpp
FileNameFilters=*.h
ShouldGatherFromEditorOnlyData=false

[GatherTextStep1]
CommandletClass=GenerateGatherManifest

[GatherTextStep2]
CommandletClass=GenerateGatherArchive
bPurgeOldEmptyEntries=true

[GatherTextStep3]
CommandletClass=InternationalizationExport
bImportLoc=true

[GatherTextStep4]
CommandletClass=GenerateTextLocalizationResource
ResourceName=Game.locres
```

Texts in Blueprints and other assets need a step with `GatherTextFromAssets` as well.

**5. Gender:** if translations use something like `{WhoGender}|gender(...)`, the game has to hand it over wherever it fills in the line:

```cpp
Words.Add(TEXT("WhoGender"), bWoman ? ETextGender::Feminine : ETextGender::Masculine);
```

## After every change

1. `graphloc export`. It writes only files that change. `graphloc export --check` writes nothing and has exit code 1 if something is out of date.
2. Let Unreal gather, import and compile. In PowerShell, the quotes around `-config` are needed, or it is cut at the dot:

   ```powershell
   & "<Unreal>\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "<full path>\Game.uproject" -run=GatherText "-config=Config/Localization/Game.ini" -unattended -nullrhi
   ```

3. Package. The package holds the CSV files and `Game.locres`, not the `.po`.

To see a language: start the game with `-culture=pl`.

## Errors of `export`

`foreign-file` and `backslash` stop the export. With the others the files are written, but the C++ doesn't fit them yet.

| Code | What to do |
|---|---|
| `wrong-key` | The C++ names a key that the graph doesn't have. It compiles, and the player reads `MISSING STRING TABLE ENTRY`. Correct the key, or add the line |
| `table-not-loaded` | The row for `StartupModule` is in the message |
| `outside-content` | Change `string_tables` to a folder below `Content` |
| `other-text` | A `LOCTEXT` in the C++ and the graph say different things. Ask the user which is right, or use `LOCTABLE` |
| `foreign-file` | The `.po` comes from somebody else. It may hold translations that exist nowhere else, so ask the user before you move it away |
| `backslash` | Write a real line break. Unreal reads `\n` as one anyway, but can't keep a backslash |

"Not named in the code" is only a hint: a game may put keys together while it runs.

## What Unreal doesn't tell you

- A translation that belongs to an older source text is left out without a word. `graphloc status` shows them.
- A key in a `.po` that Unreal doesn't know is only a line in the log, and the exit code stays 0.
- One key with two texts is only a warning ("Text conflict").
- Once a language is in the package, the game starts in the language of Windows.
- The font needs the letters of every language.
