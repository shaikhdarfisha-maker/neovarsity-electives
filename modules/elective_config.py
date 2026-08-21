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
                "1": [
                    "Advance Programming Concepts / Full-stack LLD and Development 1",
                    "Low Level Design / Full-stack LLD and Development 2",
                    "Advance Software Engineering / Full-stack LLD and Development 3",
                    "DSA for Competitive Programming",
                    "Data Engineering",
                    "Product Management for Software Engineers",
                ],
                "2": [
                    "Data Analytics and Visualisation - Fundamentals",
                    "Data Analytics and Visualisation - Probability and Stats",
                    "Data Analytics and Visualisation - Python Libraries",
                    "Product Analytics",
                    "Data Engineering",
                ],
            },
            "default_bucket": "1",
        },
    },

    "dsml": {
        "beginner": {
            "buckets": {
                "1": [
                    "Neural Networks",
                    "Computer Vision",
                    "Natural Language Processing",
                ],
                "2": [
                    "Data Engineering",
                    "High Level Design",
                ],
            },
            "default_bucket": "1",
        },

        "intermediate": {
            "buckets": {
                "1": [
                    "Data Engineering",
                ],
                "2": [
                    "High Level Design",
                    "Product Management for Software Engineers",
                ],
            },
            "default_bucket": "2",
        },

        "advanced": {
            "buckets": {
                "1": [
                    "Data Engineering",
                ],
                "2": [
                    "High Level Design",
                    "Product Management for Software Engineers",
                ],
                "3": [
                    "Basics of GenAI and AI Agents",
                    "Advanced AI Agents",
                ],
            },
            "default_bucket": "3",
        },
    },
}