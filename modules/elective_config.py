"""
Elective bucket configuration for Neovarsity.
"""

ELECTIVE_CONFIG = {
    "academy": {
        "beginner": {
            "buckets": {
                "A": [
                    "Advance Programming Concepts / Full-stack LLD and Development 1",
                    "Low Level Design / Full-stack LLD and Development 2",
                    "Advance Software Engineering / Full-stack LLD and Development 3",
                    "Product Management for Software Engineers",
                ],
                "B": [
                    "DSA for Competitive Programming",
                    "Data Engineering",
                    "Product Management for Software Engineers",
                ],
                "C": [
                    "Data Analytics and Visualisation - Fundamentals",
                    "Data Analytics and Visualisation - Probability and Stats",
                    "Data Analytics and Visualisation - Python Libraries",
                    "Product Analytics",
                ],
            },
            "default_bucket": "B",
        },

        "intermediate": {
            "buckets": {
                "A": [
                    "Advance Programming Concepts / Full-stack LLD and Development 1",
                    "Low Level Design / Full-stack LLD and Development 2",
                    "Advance Software Engineering / Full-stack LLD and Development 3",
                    "Product Management for Software Engineers",
                ],
                "B": [
                    "DSA for Competitive Programming",
                    "Data Engineering",
                    "Product Management for Software Engineers",
                ],
                "C": [
                    "Data Analytics and Visualisation - Fundamentals",
                    "Data Analytics and Visualisation - Probability and Stats",
                    "Data Analytics and Visualisation - Python Libraries",
                    "Product Analytics",
                ],
            },
            "default_bucket": "B",
        },

        "advanced": {
            "buckets": {
                "A": [
                    "Advance Programming Concepts / Full-stack LLD and Development 1",
                    "Low Level Design / Full-stack LLD and Development 2",
                    "Advance Software Engineering / Full-stack LLD and Development 3",
                    "DSA for Competitive Programming",
                    "Data Engineering",
                    "Product Management for Software Engineers",
                ],
                "B": [
                    "Data Analytics and Visualisation - Fundamentals",
                    "Data Analytics and Visualisation - Probability and Stats",
                    "Data Analytics and Visualisation - Python Libraries",
                    "Product Analytics",
                    "Data Engineering",
                ],
            },
            # No default: Advanced learners must actively choose a bucket.
            "default_bucket": None,
        },
    },

    "dsml": {
        "beginner": {
            "buckets": {
                "A": [
                    "Neural Networks",
                    "Computer Vision",
                    "Natural Language Processing",
                ],
                "B": [
                    "Data Engineering",
                    "High Level Design",
                ],
            },
            "default_bucket": "A",
        },

        "intermediate": {
            "buckets": {
                "A": [
                    "Data Engineering",
                ],
                "B": [
                    "High Level Design",
                    "Product Management for Software Engineers",
                ],
            },
            # No default: Int/Adv learners must actively choose a bucket.
            "default_bucket": None,
        },

        "advanced": {
            "buckets": {
                "A": [
                    "Data Engineering",
                ],
                "B": [
                    "High Level Design",
                    "Product Management for Software Engineers",
                ],
                "C": [
                    "Basics of GenAI and AI Agents",
                    "Advanced AI Agents",
                ],
            },
            "default_bucket": None,
        },
    },
}