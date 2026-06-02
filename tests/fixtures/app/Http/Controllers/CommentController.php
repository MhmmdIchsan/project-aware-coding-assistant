<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use App\Models\Post;
use App\Models\Comment;
use App\Services\CommentService;

/**
 * CommentController — fixture file for M1 parser testing.
 *
 * Covers:
 *   - Constructor injection (depends_on → CommentService)
 *   - Two model usage (uses → Post, Comment)
 *   - No view rendering (returns JSON / redirects only)
 */
class CommentController extends Controller
{
    public function __construct(
        private CommentService $commentService,
    ) {
    }

    public function index(Post $post)
    {
        $comments = $post->comments()->with('user')->latest()->get();

        return response()->json($comments);
    }

    public function store(Request $request, Post $post)
    {
        $validated = $request->validate([
            'body' => 'required|string|max:1000',
        ]);

        $comment = $this->commentService->createForPost($post, $validated, $request->user());

        return response()->json($comment, 201);
    }

    public function destroy(Post $post, Comment $comment)
    {
        $this->commentService->delete($comment);

        return response()->json(null, 204);
    }
}