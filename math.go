package main

import "errors"

// Divide 除法，除数为 0 时返回 error，避免 panic
func Divide(a, b int) (int, error) {
	if b == 0 {
		return 0, errors.New("division by zero")
	}
	return a / b, nil
}
