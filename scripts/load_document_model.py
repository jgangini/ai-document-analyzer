"""Optional INV_DATA installer. Supply an authenticated owner connection and an Oracle ONNX ZIP."""
import hashlib
from typing import NamedTuple
from zipfile import ZipFile

import oracledb


class Model(NamedTuple):
    name: str
    member: str
    size: int
    dimensions: int
    sha256: str


MODELS = {
    "small": Model("INV_E5_SMALL_0A68DCD", "multilingual_e5_small.onnx", 123021105, 384,
                   "3edf789dad194922c6131dce3b4435d9541dfa4abfaea5f6a6a6f1d6dbf2bbf2"),
    "base": Model("INV_E5_BASE_835193815A", "multilingual-e5-base.onnx", 1115110371, 768,
                  "7a0ccc522956f2047bdf00bef24d35b588599da7d20a2b2500dae8c55c0fe86f"),
}


def checked_member(archive, model):
    candidates = [entry for entry in archive.infolist() if entry.filename.endswith(".onnx")]
    if len(candidates) != 1 or (candidates[0].filename, candidates[0].file_size) != (model.member, model.size):
        raise ValueError("Unexpected ONNX package")
    with archive.open(candidates[0]) as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != model.sha256:
            raise ValueError("Unexpected ONNX digest")
    return candidates[0]


def install(connection, path, variant):
    model = MODELS[variant]
    with connection.cursor() as cur, ZipFile(path) as archive:
        cur.execute("select user,sys_context('USERENV','CURRENT_SCHEMA') from dual")
        if cur.fetchone() != ("INV_DATA", "INV_DATA"):
            raise ValueError("Connect as INV_DATA in the selected deployment")
        cur.execute("select count(*) from user_mining_models where model_name=:name", name=model.name)
        if cur.fetchone()[0]:
            raise ValueError("Model already exists. Verify it before selecting another revision.")
        member = checked_member(archive, model)
        blob = connection.createlob(oracledb.DB_TYPE_BLOB)
        # The driver manages each write on this temporary locator.
        offset = 1
        with archive.open(member) as source:
            while chunk := source.read(8 * 1024 * 1024):
                blob.write(chunk, offset)
                offset += len(chunk)
        cur.execute("""
            begin
              if dbms_lob.getlength(:payload) <> :bytes_expected
                 or dbms_crypto.hash(:payload,dbms_crypto.hash_sh256) <> hextoraw(:digest) then
                raise_application_error(-20001,'Invalid ONNX transfer');
              end if;
              dbms_vector.load_onnx_model(model_name=>:name,model_data=>:payload);
            end;""", payload=blob, bytes_expected=model.size, digest=model.sha256, name=model.name)
        cur.execute(f"""select vector_dimension_count(vector_embedding({model.name}
                        using 'query: documento' as data)) from dual""")
        if cur.fetchone()[0] != model.dimensions:
            raise RuntimeError("Unexpected output dimensions. Do not activate this revision.")
        return model.name
