# Edit a Studio revision in an external CAD tool

Studio runs in a browser. You can pass a working copy to a compatible CAD tool and upload the edited file as a new revision. No Studio desktop helper is required.

1. In Studio, select a saved revision.
2. Below the preview, open **More** and select **Edit a copy in your CAD tool**.
3. Open the downloaded `working-copy.sc` file in a compatible CAD tool.
4. Edit the part and save the file on your computer.
5. In Studio, select **Save edited revision**.
6. Choose the edited `.sc` file.
7. Wait for Studio to show the new revision.
8. When you finish, select **Close edit**.

The returned edit must be an `.sc` file. You can import a STEP file as a new project, but you cannot use STEP to return an edit to the same revision. Wait for the new revision before you send another copy.

## Recover an edit

Keep the file until Studio shows the new revision.
If the connection fails, reopen Studio and select **Recover edit**.
Studio finds the last revision for your account.
If the save did not finish, select **Save edited revision** and choose the same file.
Studio reuses the result for a repeated save from the same parent.

If the project changed elsewhere, compare the revisions before you start a new edit.
Close the old edit and open the revision you need.
After 24 hours, the session expires.
Keep your local file and open a new session.

An operator can set up [optional automatic import](../docs/integrations.md#optional-external-cad-exchange) from an external tool. The browser file flow above works without it.
