# Project Rules

- **Git Rules**: NEVER run `git commit` or `git push` unless the user EXPLICITLY asks you to do so. Under no circumstances should you proactively push changes to Git without explicit authorization from the user.

- **Indexing & Exploration Rules**: 
  - DO NOT attempt to read, index, or explore the contents of the following directories:
    - `**/dockercomposeBinFilesLogs/**/pgdata`
    - `**/dockercomposeBinFilesLogs/**/logs`
  - If you encounter a "Permission Denied" error (EACCES) in these paths, ignore the directory silently and do not attempt to bypass permissions.