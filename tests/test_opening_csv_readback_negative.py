"""Pure Python negative controls against the synthetic verifier; no native dependency."""
import unittest
from verify_synthetic_opening_csv import csv_rows
PID="12345678"*4
HEADER="profile,project_ref,revision,source_kind,mark,host_wall,station_datum,center_mm,jamb_min_mm,jamb_max_mm,width_mm,base_above_ffl_mm,head_above_ffl_mm,height_mm\r\n"
PREFIX="archi_exterior_openings_v1,project_"+PID+",1,pdf,"
DOOR=PREFIX+"D01,south,west_to_east,1750,1325,2175,850,0,2050,2050\r\n"
WINDOW=PREFIX+"W01,east,south_to_north,2200,1575,2825,1250,910,1960,1050\r\n"
R1=HEADER+DOOR+WINDOW
R2=R1.replace(",1,pdf,",",2,pdf,").replace("1750,1325,2175","2050,1625,2475")
class Schedule(unittest.TestCase):
    def test_expected(self):
        self.assertEqual(csv_rows(R1.encode(),PID,1)["D01"][0],1750)
        self.assertEqual(csv_rows(R2.encode(),PID,2)["D01"][0],2050)
    def test_bad(self):
        for bad in (R2,R2.replace(",2,pdf,",",1,pdf,"),HEADER+DOOR+DOOR,
                    R1.replace("D01","D1"),R1.replace("W01","D01"),R1.replace("W01","W02"),
                    R1.replace("south,","north,"),R1.replace("east,south_to_north","west,south_to_north"),
                    R1.replace("center_mm","center_m"),R1.replace("850,0","850,1"),
                    R1.replace("2200,","2300,"),R1.replace("910,","0,"),
                    R1.replace("1750","1.75e3"),R1.replace(PID,32*"0"),
                    R1.replace("_v1","_v2"),R1.replace("pdf","dxf"),R1+DOOR):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):csv_rows(bad.encode(),PID,1)
if __name__=="__main__":unittest.main()
