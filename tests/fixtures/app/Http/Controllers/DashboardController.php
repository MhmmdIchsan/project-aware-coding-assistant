<?php

namespace App\Http\Controllers\Admin;

use App\Http\Controllers\Controller;
use App\Models\User;
use App\Models\Post;

/**
 * Admin\DashboardController — fixture file for M1 parser testing.
 *
 * Covers:
 *   - Nested namespace (Admin sub-namespace)
 *   - Multiple model usage (uses → User, Post)
 *   - No service injection
 *   - View rendering with admin. prefix
 */
class DashboardController extends Controller
{
    public function index()
    {
        $totalUsers = User::count();
        $totalPosts = Post::count();
        $recentPosts = Post::with('user')->latest()->take(10)->get();

        return view('admin.dashboard', compact('totalUsers', 'totalPosts', 'recentPosts'));
    }

    public function users()
    {
        $users = User::withCount('posts')->paginate(20);

        return view('admin.users', compact('users'));
    }
}