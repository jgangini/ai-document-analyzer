"""Emit the restricted Oracle call specification from the deployed viewer source."""
from pathlib import Path
import sys


def definition():
    path = Path(__file__).resolve().parents[1] / "apex/app/shared-components/static-files/invoice-transcript.js"
    source = path.read_text(encoding="utf8").removeprefix("window.InvoiceTranscript = ")
    if not source.startswith("class InvoiceTranscript ") or "}}" in source:
        raise ValueError("Review the transcript class and Oracle inline delimiters")
    return """create or replace function inv_data.inv_build_passages(
 p_lines json,p_chars number,p_overlap number) return json
 as mle language javascript pure
{{
""" + source + """
return InvoiceTranscript.passages(P_LINES,P_CHARS,P_OVERLAP);
}};"""


if __name__ == "__main__":
    sys.stdout.buffer.write(("set define off\nset sqlblanklines on\n" + definition() +
                             "\n/\nshow errors function inv_data.inv_build_passages\n").encode("utf8"))
