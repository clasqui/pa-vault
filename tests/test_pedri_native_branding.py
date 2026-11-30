"""Source contracts for the narrowly scoped native PEDRI integration."""
from pathlib import Path
import re
import unittest


SOURCE = (Path(__file__).resolve().parents[1] /
          "wxparaver-4.12.0/src/wxparaver/src/popupmenu.cpp")


class PedriNativeBranding(unittest.TestCase):
    def test_native_cli_and_staging_use_canonical_pedri_name(self):
        source = SOURCE.read_text()
        self.assertFalse('wxT( "pa-vault" )' in source, "Legacy CLI command remains")
        self.assertFalse('wxT( "pa-vault-" )' in source, "Legacy staging prefix remains")
        for tail in (
            'wxT( "analysis" ), wxT( "current" )',
            'wxT( "list" ), wxT( "--type" ), wxT( "analysis" )',
            'wxT( "capture" ), wxT( "--analysis" ), analysis',
        ):
            self.assertIn('wxT( "pedri" ), wxT( "--vault" ), vault, ' + tail, source)
        self.assertIn('destinationCommand{ wxT( "pedri" ), wxT( "--vault" ), vault }', source)
        self.assertIn('CreateTempFileName( wxT( "pedri-" ) )', source)

    def test_pedri_home_precedes_legacy_fallback_before_directory_prompt(self):
        source = SOURCE.read_text()
        body = source[source.index("  wxString vault;"):source.index("  wxFileName vaultPath")]
        self.assertRegex(body, r'if\( !wxGetEnv\( wxT\( "PEDRI_HOME" \), &vault \) \|\| vault\.IsEmpty\(\) \)\s*wxGetEnv\( wxT\( "PA_VAULT_HOME" \), &vault \);')
        self.assertRegex(body, r'if\( vault\.IsEmpty\(\) \)\s*\{\s*wxDirDialog')
        self.assertLess(body.index('"PEDRI_HOME"'), body.index('"PA_VAULT_HOME"'))
        self.assertLess(body.index('"PA_VAULT_HOME"'), body.index("wxDirDialog"))

    def test_native_actions_and_dialogs_name_pedri(self):
        source = SOURCE.read_text()
        strings = re.findall(r'_\(\s*"((?:[^"\\]|\\.)*)"\s*\)', source)
        self.assertIn("Save evidence to PEDRI…", strings)
        self.assertIn("Add views to existing PEDRI evidence…", strings)
        self.assertIn("Select PEDRI directory", strings)
        self.assertIn("Save evidence to PEDRI", strings)
        self.assertIn("Add views to PEDRI", strings)
        for text in strings:
            self.assertNotIn("pa-vault", text)
            if text.startswith(("Save evidence", "Add views")):
                self.assertIn("PEDRI", text)
        self.assertIn(r"Evidence saved to PEDRI.\nEvidence ID: ", strings)
        self.assertIn(r"Views added to existing PEDRI evidence.\nEvidence ID: ", strings)


if __name__ == "__main__":
    unittest.main()