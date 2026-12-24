"""Rendering: the draw-list contract, renderer backends, and backend selection.

Backend modules (`gpu`, `cpu`) import their native dependencies, so they are
only imported when a renderer is actually created.
"""
