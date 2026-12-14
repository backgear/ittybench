#!/usr/bin/env python3
"""Check shared geometry and bit-for-bit compatibility with the original g2 fixture."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

SOURCE = r'''
#include "motion_paths.h"
#include <cassert>
#include <cstring>
#include <vector>
struct Point { float x, y; };
int main() {
  std::vector<Point> shared, original, square;
  motion_paths::serpentine([&](float x, float y) { shared.push_back({x,y}); });
  // Frozen reference from examples/g2-planner/main.cpp before extraction.
  const float pi=3.14159265f, radius=1.5f, chord=0.6f, straight=6, last=3;
  const int rows=6;
  float x=0,y=0; int dir=1;
  for(int r=0;r<rows;++r) {
    x+=dir*straight; original.push_back({x,y});
    const float cx=x,cy=y-radius;
    const int n=(int)std::ceil(pi*radius/chord);
    for(int i=1;i<=n;++i) {
      const float th=pi/2-i*pi/n;
      original.push_back({cx+dir*radius*std::cos(th),cy+radius*std::sin(th)});
    }
    y-=2*radius; x=cx; dir=-dir;
  }
  original.push_back({x+dir*last,y});
  assert(shared.size()==55 && original.size()==shared.size());
  for(unsigned i=0;i<shared.size();++i) {
    assert(!std::memcmp(&shared[i].x,&original[i].x,sizeof(float)));
    assert(!std::memcmp(&shared[i].y,&original[i].y,sizeof(float)));
  }
  assert(shared.front().x==6 && shared.front().y==0);
  assert(shared.back().x==3 && shared.back().y==-18);
  for(int row=0;row<6;++row) {
    assert(shared[row*9].x==(row%2?0:6));
    assert(shared[row*9].y==-3*row);
  }
  motion_paths::square([&](float a,float b) { square.push_back({a,b}); });
  assert(square.size()==4);
  const Point expected[]={{20,0},{20,20},{0,20},{0,0}};
  assert(!std::memcmp(square.data(),expected,sizeof(expected)));
}
'''

class MotionPathsTest(unittest.TestCase):
    def test_original_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'test.cpp'
            source.write_text(SOURCE)
            for flags in [[], ['-fsingle-precision-constant']]:
                executable = str(Path(tmp) / 'test')
                subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-Os',
                                *flags, '-I' + str(Path(__file__).resolve().parent),
                                str(source), '-o', executable], check=True)
                subprocess.run([executable], check=True)

if __name__ == '__main__':
    unittest.main()
