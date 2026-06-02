<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use App\Models\Post;
use App\Models\Tag;
use App\Services\PostService;
use App\Services\TagService;

/**
 * PostController — fixture file for M1 parser testing.
 *
 * Covers:
 *   - Constructor injection (depends_on → PostService, TagService)
 *   - Model usage via use stmt + method call (uses → Post, Tag)
 *   - View rendering (renders → posts.index, posts.show, etc.)
 *   - Multiple methods (index, create, store, show, edit, update, destroy)
 */
class PostController extends Controller
{
    public function __construct(
        private PostService $postService,
        private TagService $tagService,
    ) {}

    public function index()
    {
        $posts = $this->postService->getAllPaginated();

        return view('posts.index', compact('posts'));
    }

    public function create()
    {
        $tags = Tag::all();

        return view('posts.create', compact('tags'));
    }

    public function store(Request $request)
    {
        $validated = $request->validate([
            'title'   => 'required|string|max:255',
            'body'    => 'required|string',
            'tag_ids' => 'array',
        ]);

        $post = $this->postService->create($validated);

        return redirect()->route('posts.show', $post)->with('success', 'Post created.');
    }

    public function show(Post $post)
    {
        $post->load('tags', 'comments.user');

        return view('posts.show', compact('post'));
    }

    public function edit(Post $post)
    {
        $tags = Tag::all();

        return view('posts.edit', compact('post', 'tags'));
    }

    public function update(Request $request, Post $post)
    {
        $validated = $request->validate([
            'title'   => 'required|string|max:255',
            'body'    => 'required|string',
            'tag_ids' => 'array',
        ]);

        $this->postService->update($post, $validated);

        return redirect()->route('posts.show', $post)->with('success', 'Post updated.');
    }

    public function destroy(Post $post)
    {
        $this->postService->delete($post);

        return redirect()->route('posts.index')->with('success', 'Post deleted.');
    }
}