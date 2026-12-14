"""Talent Market Scout: a human-in-the-loop LangGraph agent that turns a hiring request into a market brief."""

from scout import netfix

netfix.apply()  # see netfix.py: avoids 30 s stalls on networks with broken IPv6
