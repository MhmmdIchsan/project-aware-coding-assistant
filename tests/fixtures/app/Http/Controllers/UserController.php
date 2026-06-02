<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use App\Models\User;

/**
 * UserController — fixture file for M1 parser testing.
 *
 * Covers:
 *   - NO constructor injection (no depends_on edges)
 *   - Direct model usage without service layer (uses → User)
 *   - View rendering (renders → profile.show, profile.edit)
 */
class UserController extends Controller
{
    public function show(Request $request)
    {
        $user = $request->user();

        return view('profile.show', compact('user'));
    }

    public function update(Request $request)
    {
        $validated = $request->validate([
            'name' => 'required|string|max:255',
            'email' => 'required|email|unique:users,email,' . $request->user()->id,
        ]);

        $request->user()->update($validated);

        return redirect()->route('profile.show')->with('success', 'Profile updated.');
    }
}