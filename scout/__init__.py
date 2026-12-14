"""Talent Market Scout: a human-in-the-loop LangGraph agent that turns a hiring request into a market brief."""

from . import netfix as _netfix

_netfix.apply()  # see netfix.py: avoids 30 s stalls on networks with broken IPv6
