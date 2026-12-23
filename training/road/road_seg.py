# -*- coding: utf-8 -*-
"""검은 길 세그멘테이션 모델. 입력 112x112 RGB(-1~1), 출력 56x56 길 logit."""
import torch
from torch import nn
import torch.nn.functional as F

SIZE = 112


def block(i, o, stride=1, dil=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, stride=stride, padding=dil, dilation=dil, bias=False),
                         nn.BatchNorm2d(o), nn.ReLU())


class RoadSeg(nn.Module):
    def __init__(self):
        super(RoadSeg, self).__init__()
        self.e1 = block(3, 16, 2)                                       # 56
        self.e2 = nn.Sequential(block(16, 32, 2), block(32, 32))        # 28
        self.e3 = nn.Sequential(block(32, 48, 2), block(48, 48))        # 14
        self.mid = nn.Sequential(block(48, 64, 1, 2), block(64, 48, 1, 4))
        self.d2 = block(48 + 32, 32)
        self.d1 = block(32 + 16, 16)
        self.out = nn.Conv2d(16, 1, 1)

    def forward(self, x):
        a = self.e1(x)
        b = self.e2(a)
        c = self.mid(self.e3(b))
        c = F.interpolate(c, scale_factor=2, mode='nearest')
        c = self.d2(torch.cat((c, b), 1))
        c = F.interpolate(c, scale_factor=2, mode='nearest')
        return self.out(self.d1(torch.cat((c, a), 1)))
