import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from robodatasetdoctor.audit import InputError
from robodatasetdoctor.lerobot import preflight,load_parquet_preflight

def fixture():
    info={"codebase_version":"v3.0","total_frames":4,"total_episodes":2,"fps":10,
          "features":{"action":{"shape":[2],"names":["a","b"]},"observation.state":{"shape":[1],"names":["s"]},"cam":{"dtype":"video"}}}
    frames=[{"episode_index":i//2,"frame_index":i%2,"index":i,"timestamp":(i%2)/10,"action":[1.,2.],"observation.state":[3.]} for i in range(4)]
    episodes=[{"episode_index":i,"dataset_from_index":i*2,"dataset_to_index":i*2+2,"length":2,
               "videos/cam/chunk_index":0,"videos/cam/file_index":0,"videos/cam/from_timestamp":i*.2,"videos/cam/to_timestamp":(i+1)*.2} for i in range(2)]
    return frames,episodes,info

class Preflight(unittest.TestCase):
    def codes(self,f,e,i): return preflight(f,e,i)["summary"]["by_code"]
    def test_complete(self):
        r=preflight(*fixture(),max_gap=.15)
        self.assertEqual(r["summary"]["total"],0)
        self.assertEqual(r["lerobot_v3"]["valid_video_metadata_ranges"],2)
        self.assertFalse(r["lerobot_v3"]["camera_files_verified"])
    def test_grouped_motor_names(self):
        f,e,i=fixture()
        for k in ("action", "observation.state"):
            i["features"][k]["names"]={"motors":i["features"][k]["names"]}
        r=preflight(f,e,i)
        self.assertEqual(r["summary"]["total"],0)
        self.assertEqual(r["lerobot_v3"]["declared_action_channels"],["a","b"])
        self.assertEqual(r["lerobot_v3"]["state_vector_channels"],["s"])
        self.assertIsInstance(i["features"]["action"]["names"],dict)
    def test_invalid_grouped_motor_names(self):
        for names in ({"motors":["a"]},{"motors":["a","a"]},
                      {"motors":["a",2]},{"motors":["a"," "]},
                      {"motors":["a","b"],"other":[]},{"other":["a","b"]},
                      {"motors":{"nested":["a","b"]}}):
            with self.subTest(names=names):
                f,e,i=fixture()
                i["features"]["action"]["names"]=names
                with self.assertRaises(InputError): preflight(f,e,i)
    def test_invalid_grouped_state_names(self):
        f,e,i=fixture()
        i["features"]["observation.state"]["names"]={"motors":["x","y"]}
        with self.assertRaises(InputError): preflight(f,e,i)
    def test_missing_frame(self):
        f,e,i=fixture();del f[1];c=self.codes(f,e,i);self.assertIn("FRAME_TOTAL_MISMATCH",c);self.assertIn("EPISODE_RANGE_MISMATCH",c)
    def test_action_shape_extra(self):
        f,e,i=fixture();f[0]["action"].append(3)
        self.assertIn("ACTION_VECTOR_SHAPE",self.codes(f,e,i))
    def test_action_string_fails(self):
        f,e,i=fixture();f[0]["action"][0]="1"
        self.assertIn("INVALID_ACTION_VECTOR",self.codes(f,e,i))
    def test_action_nonfinite(self):
        f,e,i=fixture();f[0]["action"][0]=float("inf")
        self.assertIn("INVALID_ACTION_VECTOR",self.codes(f,e,i))
    def test_bad_state(self):
        f,e,i=fixture();f[0]["observation.state"]=[]
        self.assertIn("STATE_VECTOR_SHAPE",self.codes(f,e,i))
    def test_state_nonfinite(self):
        f,e,i=fixture();f[0]["observation.state"]=[float("nan")]
        self.assertIn("INVALID_STATE",self.codes(f,e,i))
    def test_duplicate_metadata(self):
        f,e,i=fixture();e[1]=copy.deepcopy(e[0]);c=self.codes(f,e,i)
        self.assertIn("DUPLICATE_EPISODE_METADATA",c);self.assertIn("EPISODE_SET_MISMATCH",c)
    def test_range_overlap(self):
        f,e,i=fixture();e[1]["dataset_from_index"]=1;e[1]["dataset_to_index"]=3
        self.assertIn("EPISODE_RANGE_COVERAGE",self.codes(f,e,i))
    def test_video_bad_range(self):
        f,e,i=fixture();e[0]["videos/cam/from_timestamp"]=5
        self.assertIn("INVALID_VIDEO_METADATA",self.codes(f,e,i))
    def test_video_wrong_duration(self):
        f,e,i=fixture();e[0]["videos/cam/to_timestamp"]=10
        self.assertIn("VIDEO_DURATION_MISMATCH",self.codes(f,e,i))
    def test_invalid_version(self):
        f,e,i=fixture();i["codebase_version"]="v2.1"
        with self.assertRaises(InputError): preflight(f,e,i)
    def test_unknown_bound(self):
        with self.assertRaises(InputError): preflight(*fixture(),bounds={"z":(0,1)})
    def test_duplicate_channel_name(self):
        f,e,i=fixture();i["features"]["action"]["names"]=["a","a"]
        with self.assertRaises(InputError): preflight(f,e,i)
    def test_declared_id_set(self):
        f,e,i=fixture();f[0]["episode_index"]=99
        self.assertIn("EPISODE_SET_MISMATCH",self.codes(f,e,i))

@unittest.skipUnless(importlib.util.find_spec("pyarrow"),"optional pyarrow absent")
class ParquetCLI(unittest.TestCase):
    def test_native_cli_and_provenance(self):
        import pyarrow as pa
        import pyarrow.parquet as pq
        f,e,i=fixture()
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder); fp=p/"f.parquet";ep=p/"e.parquet";ip=p/"info.json"
            pq.write_table(pa.Table.from_pylist(f),fp);pq.write_table(pa.Table.from_pylist(e),ep);ip.write_text(json.dumps(i))
            cmd=[sys.executable,"-m","robodatasetdoctor",str(fp),"--lerobot-v3-info",str(ip),"--lerobot-v3-episodes",str(ep),"--json"]
            res=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(res.returncode,0,res.stderr);out=json.loads(res.stdout)
            self.assertEqual(set(out["lerobot_v3"]["input_sha256"]),{"frames","episodes","info"})
            self.assertEqual(len(out["lerobot_v3"]["input_sha256"]["frames"]),64)
            self.assertEqual(subprocess.run(cmd+["--camera","cam"],capture_output=True).returncode,2)
            f[0]["action"]=[1.];pq.write_table(pa.Table.from_pylist(f),fp)
            bad=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(bad.returncode,1,bad.stderr);self.assertIn("ACTION_VECTOR_SHAPE",json.loads(bad.stdout)["summary"]["by_code"])
