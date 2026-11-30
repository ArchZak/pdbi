from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pyarrow.parquet as pq
import live_sources
import pipeline
from wizard_provider import draft_query


class SearchCoverage(unittest.TestCase):
    def test_name_and_combination_provenance(self):
        with TemporaryDirectory() as tmp:
            for motif, expected in [("", {"MACDEFG", "ACD", "MQQQQ"}), ("ACD", {"MACDEFG", "ACD"})]:
                run = Path(tmp) / (motif or "name")
                pipeline.start(run, Path(pipeline.__file__).with_name("fixtures"), 9606, motif, "HeMoGlObIn")
                rows = {r["sequence"]: r["source_records"] for r in pq.read_table(run / "result.parquet").to_pylist()}
                self.assertEqual(set(rows), expected)
                self.assertEqual(rows["MACDEFG"], [{"source":"uniprot", "id":"DEMO-U1"}])
                self.assertEqual(rows["ACD"], [{"source":"pdb", "id":"DEMO-P2_1"}])

    def test_query_forms(self):
        for suffix, fields in [("named hemoglobin", {"protein_name":"hemoglobin"}),
                               ("named hemoglobin containing ACD", {"protein_name":"hemoglobin", "motif":"ACD"}),
                               ("containing ACD", {"motif":"ACD"})]:
            self.assertEqual(draft_query("Find human proteins " + suffix), dict(organism=9606, **fields))
        with self.assertRaises(pipeline.InvalidQuery):
            pipeline.structured_query({"organism":9606, "motif":" ", "protein_name":""})

    @patch("live_sources.request")
    def test_recorded_aliases(self, fetch):
        q = pipeline.structured_query({"organism":9606, "protein_name":"HB alpha"})
        record = {"primaryAccession":"U1","organism":{"taxonId":9606},"sequence":{"value":"MACD"},
                  "proteinDescription":{"alternativeNames":[{"shortNames":[{"value":"Hb alpha"}]}]}}
        fetch.return_value = ({"results":[record]}, {"x-uniprot-release":"v1"})
        self.assertEqual(len(live_sources.uniprot_page(q,None,None)[0]),1)
        entity = {"rcsb_id":"X_1","entity_poly":{"rcsb_entity_polymer_type":"Protein","pdbx_seq_one_letter_code_can":"MACD"},
                  "rcsb_entity_source_organism":[{"ncbi_taxonomy_id":9606}],
                  "rcsb_polymer_entity_container_identifiers":{"reference_sequence_identifiers":[]},
                  "rcsb_polymer_entity":{"rcsb_macromolecular_names_combined":[{"name":"Hb alpha"}]}}
        fetch.return_value = ({"data":{"polymer_entities":[entity]}}, {})
        self.assertEqual(len(live_sources.pdb_page(q,["X_1"],None)[0]),1)
