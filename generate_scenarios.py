import os
import json
from collections import Counter

os.makedirs("evaluation/scenarios", exist_ok=True)

scenarios = [

    # ============================================================
    # T1 — Migration change (6 scenarios)
    # ============================================================
    {
    "scenario_id": "SC-01",
    "type": "T1",
    "complexity": "High",
    "description": "Add new column 'slug' to posts table migration",
    "query": "I want to add a new 'slug' column to the posts migration. What components will be affected?",
    "source_node_id": "2024_01_01_000001_create_posts_table",
    "ground_truth": {
        "direct": ["App\\Models\\Post"],
        "indirect": [
        "App\\Models\\Comment","App\\Models\\User","App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "potential": [
        "GET:/posts","POST:/posts","GET:/posts/create","GET:/posts/{post}",
        "GET:/posts/{post}/edit","PUT:/posts/{post}","DELETE:/posts/{post}",
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/admin/dashboard","GET:/admin/users"
        ]
    },
    "notes": "Migration change → Model must update $fillable/$casts → Controllers that use Model affected"
    },
    {
    "scenario_id": "SC-02",
    "type": "T1",
    "complexity": "High",
    "description": "Rename 'posts' table to 'articles'",
    "query": "I want to rename the 'posts' table to 'articles'. What components will break?",
    "source_node_id": "2024_01_01_000001_create_posts_table",
    "ground_truth": {
        "direct": ["App\\Models\\Post"],
        "indirect": [
        "App\\Models\\Comment","App\\Models\\User","App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "potential": [
        "GET:/posts","POST:/posts","GET:/posts/create","GET:/posts/{post}",
        "GET:/posts/{post}/edit","PUT:/posts/{post}","DELETE:/posts/{post}",
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/admin/dashboard","GET:/admin/users"
        ]
    },
    "notes": "Table rename = same impact as column add from migration perspective"
    },
    {
    "scenario_id": "SC-03",
    "type": "T1",
    "complexity": "Medium",
    "description": "Add foreign key constraint to comments migration",
    "query": "I want to add a new foreign key to the comments table. What will be affected?",
    "source_node_id": "2024_01_01_000002_create_comments_table",
    "ground_truth": {
        "direct": ["App\\Models\\Comment"],
        "indirect": [
        "App\\Models\\User","App\\Models\\Post",
        "App\\Http\\Controllers\\CommentController"
        ],
        "potential": [
        "App\\Http\\Controllers\\Admin\\DashboardController",
        "App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}"
        ]
    },
    "notes": "Comments migration → Comment model → CommentController → comment routes"
    },
    {
    "scenario_id": "SC-04",
    "type": "T1",
    "complexity": "Medium",
    "description": "Add 'email_verified_at' column to users migration",
    "query": "Adding a new nullable column to the users migration. What components depend on the users table?",
    "source_node_id": "2024_01_01_000000_create_users_table",
    "ground_truth": {
        "direct": ["App\\Models\\User"],
        "indirect": [
        "App\\Models\\Comment","App\\Models\\Post",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "potential": [
        "App\\Http\\Controllers\\CommentController",
        "App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "GET:/admin/dashboard","GET:/admin/users"
        ]
    },
    "notes": "User migration → User model → Dashboard (uses User) → admin routes"
    },
    {
    "scenario_id": "SC-05",
    "type": "T1",
    "complexity": "Medium",
    "description": "Add unique index on tags.slug column",
    "query": "I want to add a unique index on the slug column in the tags migration. What is affected?",
    "source_node_id": "2024_01_01_000003_create_tags_table",
    "ground_truth": {
        "direct": ["App\\Models\\Tag"],
        "indirect": [
        "App\\Models\\Post",
        "App\\Http\\Controllers\\PostController"
        ],
        "potential": [
        "App\\Models\\Comment","App\\Models\\User",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController",
        "GET:/posts","POST:/posts","GET:/posts/create"
        ]
    },
    "notes": "Tag migration → Tag model → Post (belongsToMany) → PostController"
    },
    {
    "scenario_id": "SC-06",
    "type": "T1",
    "complexity": "High",
    "description": "Drop post_tag pivot table migration",
    "query": "I want to drop the post_tag pivot table. Which components will break?",
    "source_node_id": "2024_01_01_000003_create_tags_table",
    "ground_truth": {
        "direct": ["App\\Models\\Tag"],
        "indirect": [
        "App\\Models\\Post",
        "App\\Http\\Controllers\\PostController"
        ],
        "potential": [
        "App\\Models\\Comment","App\\Models\\User",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController",
        "GET:/posts","POST:/posts","GET:/posts/create"
        ]
    },
    "notes": "pivot table belongs to same migration file as tags"
    },

    # ============================================================
    # T2 — Model change (5 scenarios)
    # ============================================================
    {
    "scenario_id": "SC-07",
    "type": "T2",
    "complexity": "Medium",
    "description": "Add new fillable field to Post model",
    "query": "I want to add 'excerpt' to the Post model $fillable array. What needs to be updated?",
    "source_node_id": "App\\Models\\Post",
    "ground_truth": {
        "direct": [
        "App\\Models\\Comment","App\\Models\\User","App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "indirect": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit","PUT:/posts/{post}",
        "DELETE:/posts/{post}","GET:/posts/{post}/comments",
        "POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/admin/dashboard","GET:/admin/users"
        ],
        "potential": []
    },
    "notes": "Model change propagates to all controllers and routes that use Post"
    },
    {
    "scenario_id": "SC-08",
    "type": "T2",
    "complexity": "Medium",
    "description": "Remove belongsToMany tags relationship from Post",
    "query": "I want to remove the tags() relationship from the Post model. What will break?",
    "source_node_id": "App\\Models\\Post",
    "ground_truth": {
        "direct": [
        "App\\Models\\Comment","App\\Models\\User","App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "indirect": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit","PUT:/posts/{post}",
        "DELETE:/posts/{post}","GET:/posts/{post}/comments",
        "POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/admin/dashboard","GET:/admin/users"
        ],
        "potential": []
    },
    "notes": "PostController uses Tag model via tags() relationship"
    },
    {
    "scenario_id": "SC-09",
    "type": "T2",
    "complexity": "Medium",
    "description": "Add new scope to Comment model",
    "query": "I want to add a scopeApproved() method to the Comment model. What components are affected?",
    "source_node_id": "App\\Models\\Comment",
    "ground_truth": {
        "direct": [
        "App\\Models\\User","App\\Models\\Post",
        "App\\Http\\Controllers\\CommentController"
        ],
        "indirect": [
        "App\\Http\\Controllers\\Admin\\DashboardController",
        "App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}"
        ],
        "potential": [
        "GET:/admin/dashboard","GET:/admin/users",
        "GET:/posts","POST:/posts","GET:/posts/create"
        ]
    },
    "notes": "Scope methods don't change external interface much but affect all consumers"
    },
    {
    "scenario_id": "SC-10",
    "type": "T2",
    "complexity": "Low",
    "description": "Change User model $hidden fields",
    "query": "I want to modify the $hidden array in the User model to add 'api_token'. What is affected?",
    "source_node_id": "App\\Models\\User",
    "ground_truth": {
        "direct": [
        "App\\Models\\Comment","App\\Models\\Post",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "indirect": [
        "App\\Http\\Controllers\\CommentController",
        "App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "GET:/admin/dashboard","GET:/admin/users"
        ],
        "potential": [
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/posts","POST:/posts","GET:/posts/create"
        ]
    },
    "notes": "User model change propagates to all components using User"
    },
    {
    "scenario_id": "SC-11",
    "type": "T2",
    "complexity": "Low",
    "description": "Add cast for Tag model name field",
    "query": "I want to add a cast to lowercase for the 'name' field in Tag model. What is affected?",
    "source_node_id": "App\\Models\\Tag",
    "ground_truth": {
        "direct": [
        "App\\Models\\Post",
        "App\\Http\\Controllers\\PostController"
        ],
        "indirect": [
        "App\\Models\\Comment","App\\Models\\User",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController",
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit",
        "PUT:/posts/{post}","DELETE:/posts/{post}"
        ],
        "potential": [
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/admin/dashboard","GET:/admin/users"
        ]
    },
    "notes": "Tag is only used via Post, so impact is narrower"
    },

    # ============================================================
    # T3 — Controller change (4 scenarios)
    # ============================================================
    {
    "scenario_id": "SC-12",
    "type": "T3",
    "complexity": "Low",
    "description": "Add new method to PostController",
    "query": "I want to add a 'publish' method to PostController. What routes need to be updated?",
    "source_node_id": "App\\Http\\Controllers\\PostController",
    "ground_truth": {
        "direct": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit",
        "PUT:/posts/{post}","DELETE:/posts/{post}"
        ],
        "indirect": [],
        "potential": [
        "posts.index","posts.create","posts.show","posts.edit"
        ]
    },
    "notes": "Controller directly dispatched by routes; views potentially need updates"
    },
    {
    "scenario_id": "SC-13",
    "type": "T3",
    "complexity": "Medium",
    "description": "Rename PostController::store to PostController::create",
    "query": "I want to rename the store() method in PostController to create(). What breaks?",
    "source_node_id": "App\\Http\\Controllers\\PostController",
    "ground_truth": {
        "direct": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit",
        "PUT:/posts/{post}","DELETE:/posts/{post}"
        ],
        "indirect": [],
        "potential": [
        "posts.index","posts.create","posts.show","posts.edit"
        ]
    },
    "notes": "Method rename breaks route dispatch_to mapping"
    },
    {
    "scenario_id": "SC-14",
    "type": "T3",
    "complexity": "Low",
    "description": "Add auth middleware to CommentController",
    "query": "I want to add auth middleware to all CommentController methods via constructor. What is affected?",
    "source_node_id": "App\\Http\\Controllers\\CommentController",
    "ground_truth": {
        "direct": [
        "GET:/posts/{post}/comments",
        "POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}"
        ],
        "indirect": [],
        "potential": []
    },
    "notes": "CommentController maps directly to comment routes only"
    },
    {
    "scenario_id": "SC-15",
    "type": "T3",
    "complexity": "Low",
    "description": "Change UserController to use UserService",
    "query": "I want to refactor UserController to inject a UserService dependency. What needs updating?",
    "source_node_id": "App\\Http\\Controllers\\UserController",
    "ground_truth": {
        "direct": [
        "GET:/profile","PUT:/profile","GET:/about"
        ],
        "indirect": [],
        "potential": [
        "profile.show"
        ]
    },
    "notes": "UserController only maps to profile and about routes"
    },

    # ============================================================
    # T4 — Service change (4 scenarios)
    # ============================================================
    {
    "scenario_id": "SC-16",
    "type": "T4",
    "complexity": "Medium",
    "description": "Rename PostService::getAllPaginated to PostService::paginate",
    "query": "I want to rename PostService::getAllPaginated() to paginate(). What controllers will break?",
    "source_node_id": "App\\Http\\Controllers\\PostController",
    "ground_truth": {
        "direct": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit",
        "PUT:/posts/{post}","DELETE:/posts/{post}"
        ],
        "indirect": [],
        "potential": [
        "posts.index","posts.create","posts.show","posts.edit"
        ]
    },
    "notes": "Service rename breaks controller that calls it; routes are downstream"
    },
    {
    "scenario_id": "SC-17",
    "type": "T4",
    "complexity": "Medium",
    "description": "Remove PostService::delete method",
    "query": "I want to remove the delete() method from PostService. Which components call this method?",
    "source_node_id": "App\\Http\\Controllers\\PostController",
    "ground_truth": {
        "direct": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit",
        "PUT:/posts/{post}","DELETE:/posts/{post}"
        ],
        "indirect": [],
        "potential": [
        "posts.index","posts.create","posts.show","posts.edit"
        ]
    },
    "notes": "PostController::destroy calls postService-&gt;delete()"
    },
    {
    "scenario_id": "SC-18",
    "type": "T4",
    "complexity": "Medium",
    "description": "Add new dependency to CommentService constructor",
    "query": "I want to add a NotificationService dependency to CommentService constructor. What is affected?",
    "source_node_id": "App\\Http\\Controllers\\CommentController",
    "ground_truth": {
        "direct": [
        "GET:/posts/{post}/comments",
        "POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}"
        ],
        "indirect": [],
        "potential": []
    },
    "notes": "CommentController depends on CommentService → routes affected"
    },
    {
    "scenario_id": "SC-19",
    "type": "T4",
    "complexity": "Low",
    "description": "Extract TagService from PostController",
    "query": "I want to move tag logic from PostController into a dedicated TagService. What routes are at risk?",
    "source_node_id": "App\\Http\\Controllers\\PostController",
    "ground_truth": {
        "direct": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit",
        "PUT:/posts/{post}","DELETE:/posts/{post}"
        ],
        "indirect": [],
        "potential": [
        "posts.index","posts.create","posts.show","posts.edit"
        ]
    },
    "notes": "Refactoring PostController → all its routes at risk"
    },

    # ============================================================
    # T5 — Route change (3 scenarios)
    # ============================================================
    {
    "scenario_id": "SC-20",
    "type": "T5",
    "complexity": "Low",
    "description": "Change GET:/posts URI to GET:/articles",
    "query": "I want to change the URI from /posts to /articles for the posts listing route. What breaks?",
    "source_node_id": "GET:/posts",
    "ground_truth": {
        "direct": [],
        "indirect": [],
        "potential": []
    },
    "notes": "Route is a source node — forward traversal finds no dependents (routes are not depended upon). Backward: dispatches to PostController."
    },
    {
    "scenario_id": "SC-21",
    "type": "T5",
    "complexity": "Low",
    "description": "Add rate limiting middleware to POST:/posts",
    "query": "I want to add throttle:60,1 middleware to the POST:/posts route. What is the impact?",
    "source_node_id": "POST:/posts",
    "ground_truth": {
        "direct": [],
        "indirect": [],
        "potential": []
    },
    "notes": "Route change — no downstream KG dependents. Impact is runtime-only (not static)."
    },
    {
    "scenario_id": "SC-22",
    "type": "T5",
    "complexity": "Low",
    "description": "Deprecate GET:/admin/dashboard route",
    "query": "I want to remove the GET:/admin/dashboard route. What else uses or links to this route?",
    "source_node_id": "GET:/admin/dashboard",
    "ground_truth": {
        "direct": [],
        "indirect": [],
        "potential": []
    },
    "notes": "Route is a leaf source — no KG dependents. But backward: dispatches to DashboardController."
    },

    # ============================================================
    # T6 — Cross-cutting / multi-component (3 scenarios)
    # ============================================================
    {
    "scenario_id": "SC-23",
    "type": "T6",
    "complexity": "High",
    "description": "Rename User model to Member (multi-component change)",
    "query": "I want to rename the User model class to Member and update all references. What is the full impact?",
    "source_node_id": "App\\Models\\User",
    "ground_truth": {
        "direct": [
        "App\\Models\\Comment","App\\Models\\Post",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "indirect": [
        "App\\Http\\Controllers\\CommentController",
        "App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "GET:/admin/dashboard","GET:/admin/users"
        ],
        "potential": [
        "GET:/posts/{post}/comments","POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/posts","POST:/posts","GET:/posts/create"
        ]
    },
    "notes": "Cross-cutting: User is referenced by Comment, Post (relationships), Dashboard, UserController"
    },
    {
    "scenario_id": "SC-24",
    "type": "T6",
    "complexity": "High",
    "description": "Move admin routes to separate prefix and controller",
    "query": "I want to restructure admin routes to use a new AdminController instead of DashboardController. What is affected?",
    "source_node_id": "App\\Http\\Controllers\\Admin\\DashboardController",
    "ground_truth": {
        "direct": [
        "GET:/admin/dashboard","GET:/admin/users"
        ],
        "indirect": [],
        "potential": [
        "admin.dashboard","admin.users"
        ]
    },
    "notes": "DashboardController maps to admin routes and admin views"
    },
    {
    "scenario_id": "SC-25",
    "type": "T6",
    "complexity": "High",
    "description": "Extract Post creation logic to PostFactory service",
    "query": "I want to extract Post model creation logic into a PostFactory service class. What chain of components must be updated?",
    "source_node_id": "App\\Models\\Post",
    "ground_truth": {
        "direct": [
        "App\\Models\\Comment","App\\Models\\User","App\\Models\\Tag",
        "App\\Http\\Controllers\\PostController",
        "App\\Http\\Controllers\\CommentController",
        "App\\Http\\Controllers\\Admin\\DashboardController"
        ],
        "indirect": [
        "GET:/posts","GET:/posts/create","POST:/posts",
        "GET:/posts/{post}","GET:/posts/{post}/edit","PUT:/posts/{post}",
        "DELETE:/posts/{post}","GET:/posts/{post}/comments",
        "POST:/posts/{post}/comments",
        "DELETE:/posts/{post}/comments/{comment}",
        "GET:/admin/dashboard","GET:/admin/users"
        ],
        "potential": []
    },
    "notes": "Factory extraction requires updating all Post consumers — maximum impact scenario"
    },
]

for sc in scenarios:
    path = f"evaluation/scenarios/{sc['scenario_id']}.json"
    with open(path, "w") as f:
        json.dump(sc, f, indent=2)

print(f"Created {len(scenarios)} scenarios")

types = Counter(s["type"] for s in scenarios)
for t, c in sorted(types.items()):
    print(f"  {t}: {c} scenarios")