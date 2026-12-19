"""Small classifier for rectified rank glyphs on a white card."""
from torch import nn

LABELS = "3456789TJQKA210ER?"


def classifier():
    layers = []
    channels = 1
    for width in (16, 32, 48):
        layers += [nn.Conv2d(channels, width, 3, padding=1, bias=False),
                   nn.BatchNorm2d(width), nn.ReLU(), nn.MaxPool2d(2)]
        channels = width
    return nn.Sequential(*layers, nn.Flatten(), nn.Linear(48*3*3, 80),
                         nn.ReLU(), nn.Dropout(.15), nn.Linear(80, len(LABELS)))
