"""Two new courses under the lip: topology and paired-pose gradients."""

import sys
import unittest
from collections import Counter
from functools import partial
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from lip_transition import (
    transition_descent,
    transition_frame,
    transition_grid,
    transition_pressure,
    transition_seed,
)
from panel_balance import skin_quality
from physical_turn import arc_turns, follow
from sleeve_fit import fit_panel
from surface_bands import _surface_links, surface_network


def sheet():
    lattice = np.arange(84).reshape(7,12)
    a, b = lattice[:-1], lattice[1:]
    cells = np.stack((a[:,:-1], a[:,1:], b[:,1:], b[:,:-1]),-1).reshape(-1,4)
    return cells, lattice[2:5,2:10]


def trace(cells, frame, hard):
    mouth = {"rim":[None]*20+frame[::-1,5].tolist(),"inside":frame[:,6:].ravel()}
    chin = {"rails":frame[0,:3][::-1,None]}
    return transition_frame(cells,hard,mouth,chin)


class LipTransition(unittest.TestCase):
    def test_trace_both_courses_without_position_or_index_hints(self):
        cells,frame=sheet()
        rng=np.random.default_rng(2026)
        ids=rng.permutation(84)
        mixed=ids[cells[rng.permutation(len(cells))]]
        mixed[::3]=mixed[::3,::-1]
        np.testing.assert_array_equal(trace(mixed,ids[frame],set()),ids[frame])
        with self.assertRaisesRegex(ValueError,"chin entry"):
            trace(cells,frame,{frame[1,2]})
        remove=np.isin(cells,frame[:,4:6]).all(1)
        with self.assertRaisesRegex(ValueError,"branched"):
            trace(cells[~remove],frame,set())
        with self.assertRaisesRegex(ValueError,"branched"):
            trace(np.vstack((cells,cells[remove])),frame,set())

    def layout(self):
        cells,frame=sheet()
        core,grid,inside,rim=transition_grid(frame,np.arange(84,96))
        outside=cells[~np.isin(cells,frame).all(1)]
        return core,inside,rim,np.vstack((outside,grid))

    def test_four_real_through_lines_and_oriented_caps(self):
        core, inside,rim,cells=self.layout()
        self.assertEqual(len(set(inside)),18)
        self.assertEqual(len(set(rim)),18)
        self.assertFalse(set(inside)&set(rim))
        edges=[(a,b) for q in cells for a,b in zip(q,np.roll(q,-1))]
        self.assertEqual(len(edges),len(set(edges)))
        degrees=Counter(a for a,b in edges)
        self.assertEqual(Counter(degrees[v] for v in inside),{3:2,4:16})
        self.assertEqual(Counter(degrees[v] for v in rim),{4:16,5:2})
        paths=surface_network(cells.tolist(),set())[0]
        tracks=follow(paths,core[:,1:-1].T,1,1)
        np.testing.assert_array_equal(tracks[:,1:-1],core[:,1:-1].T)
        with self.assertRaisesRegex(ValueError,"continuous"):
            follow(paths,core[:,[0]].T,0,0)

    def test_shared_motion_and_two_endpoint_derivative(self):
        core,inside,_,grid=self.layout()
        _,frame=sheet()
        rng=np.random.default_rng(709)
        row,col=np.indices((7,12))
        p=np.stack((2.5*col,.15*col**2+.23*row**2,1551-4.*row),-1).reshape(-1,3)
        p+=rng.normal(0,.15,p.shape)
        moves=rng.normal(0,.18,p.shape)
        points,motion=transition_seed(p,moves,frame)
        np.testing.assert_array_equal(moves,motion[:len(p)])
        paths=np.asarray(surface_network(grid.tolist(),set())[0])
        tris=grid[:,[0,1,2,2,3,0]].reshape(-1,3)

        def inspect(fn,shape,steps):
            x=rng.normal(0,.32,shape)
            _,g=fn(x)
            for vec in rng.normal(size=(6,*shape)):
                eps=2e-6
                slope=(fn(x+eps*vec)[0]-fn(x-eps*vec)[0])/(2*eps)
                np.testing.assert_allclose(slope,np.sum(vec*g),rtol=3e-6,atol=2e-5)
            return x,[],steps

        shift,_,_=fit_panel(points,motion,tris,grid,paths,np.roll(inside,-6),set(),_surface_links,
            partial(transition_descent,inspect,12),None,None,transition_pressure,core,skin_quality,paired=True)
        np.testing.assert_array_equal(shift[0,12:],shift[1,12:])
        self.assertGreater(np.linalg.norm(shift[0,:12]-shift[1,:12]),0)

    def test_splitting_an_edge_cannot_improve_the_windowed_peak(self):
        x=np.array([[0.,0,0],[12.,0,0],[12.,12.,0],[24.,12.,0]])
        y=np.vstack((x,(x[1:]+x[:-1])/2))
        a=arc_turns(x,np.array([[0,1,2,3]]))
        b=arc_turns(y,np.array([[0,4,1,5,2,6,3]]))
        np.testing.assert_allclose(a,b)
        with self.assertRaisesRegex(ValueError,"Degenerate"):
            arc_turns(x,np.array([[0,1,1,2]]))


if __name__=="__main__":
    unittest.main()
