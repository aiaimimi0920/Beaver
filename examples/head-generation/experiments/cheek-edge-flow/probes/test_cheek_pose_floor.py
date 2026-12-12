import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cheek_pose_floor import minimum

class PoseFloorTest(unittest.TestCase):
    def test_constant(self):
        self.assertEqual(minimum([],[])[0],1)
    def test_one_key_interior_minimum(self):
        self.assertAlmostEqual(minimum([-4],[[4]])[0],0)
    def test_two_key_interior_minimum(self):
        self.assertAlmostEqual(minimum([-2,-2],[[2,0],[0,2]])[0],0)
    def test_edge_minimum(self):
        self.assertAlmostEqual(minimum([-1,1],[[0,0],[0,0]])[0],0)
    def test_singular_minimum_reaches_boundary(self):
        self.assertAlmostEqual(minimum([-1,-1],[[1,1],[1,1]])[0],.75)

if __name__=="__main__":
    assert unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(PoseFloorTest)).wasSuccessful()