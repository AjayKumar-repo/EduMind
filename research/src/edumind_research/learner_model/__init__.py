"""Learner models for RQ1. Every model reads interactions in order and, for each one, predicts P(correct) before it updates.

Input table (pandas): one row per answer, with columns user_id, skill_id, item_id, order, and an observed 0/1 label
(by default the column "correct"; in the noisy-grading replay, the grader's verdict). Rows must already be sorted by
user_id then order; use prediction.sort_interactions.
"""
